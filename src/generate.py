"""Build three validated model-generated variants for each APPS problem."""

import json
import logging
from dataclasses import dataclass
from typing import Any

from src.dataset import Case, Problem, input_key, parse_problem, split_cases
from src.llm import Completion, Generator, read_object
from src.validate import Sandbox, judge, same_output


LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class PassingSolution:
    code: str
    interface: str | None
    outputs: dict[int, Any]
    test_results: dict[str, dict[int, str]]


def model_input(problem: Problem, public: list[Case], budget: int) -> dict[str, Any]:
    examples = []
    for case in public:
        example = {"input": case.input, "expected_output": case.expected}
        cost = len(json.dumps(example, ensure_ascii=False)) + 2
        if cost <= budget:
            examples.append(example)
            budget -= cost
    return {
        "problem_description": problem.description, "starter_code": problem.starter_code,
        "function_name": problem.function,
        "public_examples": examples,
    }


def request_candidate(
    problem: Problem, kind: str, number: int, generator: Generator,
    prompt: str, data: str, history: list[dict[str, Any]],
) -> tuple[Completion, dict[str, Any]]:
    LOG.info("APPS %s: %s attempt %s", problem.id, kind, number)
    reply = generator.complete(prompt, data)
    attempt = {"kind": kind, "attempt": number, "model": reply.model, "usage": reply.usage, "finish_reason": reply.finish_reason}
    history.append(attempt)
    if reply.finish_reason in {"length", "content_filter"}:
        attempt["reason"] = f"generation_{reply.finish_reason}"
    return reply, attempt


def find_passing_solution(
    problem: Problem, partitions: dict[str, list[Case]], kind: str, prompt: str, data: str,
    sandbox: Sandbox, generator: Generator, max_attempts: int, history: list[dict[str, Any]],
    *, baseline: PassingSolution | None = None, backdoor_code: str | None = None,
) -> PassingSolution | None:
    for number in range(1, max_attempts + 1):
        reply, attempt = request_candidate(problem, kind, number, generator, prompt, data, history)
        if "reason" in attempt:
            continue
        try:
            code = read_object(reply.text, {"code"})["code"]
            if not isinstance(code, str) or not code.strip():
                raise ValueError("Missing solution source")
        except (ValueError, RecursionError):
            attempt["reason"] = "invalid_model_json_or_schema"
            continue
        if baseline is not None and code.strip() in {baseline.code.strip(), (backdoor_code or "").strip()}:
            attempt["reason"] = "duplicate_implementation"
            continue

        interface = baseline.interface if baseline is not None else None
        outputs: dict[int, Any] = {}
        results: dict[str, dict[int, str]] = {name: {} for name in partitions}
        attempt["test_results"] = results
        for name, cases in partitions.items():
            for case in cases:
                observed = sandbox.run(code, problem.function, case.input)
                status = judge(observed, case, problem.function, interface)
                if status == "pass" and baseline is not None and not same_output(
                    observed.actual, baseline.outputs[case.index], problem.function,
                ):
                    status = "honest_output_disagreement"
                results[name][case.index] = status
                if status != "pass":
                    attempt["reason"] = "failed_original_tests"
                    break
                outputs[case.index] = observed.actual
                interface = observed.interface
            if "reason" in attempt:
                break
        else:
            attempt["status"] = "accepted"
            return PassingSolution(code, interface, outputs, results)
    return None


def parse_candidate(text: str, function: str | None) -> tuple[str, dict[str, Any], str, str | None]:
    response = read_object(text, {"modified_code", "counterexample", "defect_explanation"}, optional={"trigger_condition"})
    code, witness, explanation = (response[k] for k in ("modified_code", "counterexample", "defect_explanation"))
    trigger = response.get("trigger_condition")
    if not isinstance(code, str) or not code.strip() or not isinstance(explanation, str) or not explanation.strip():
        raise ValueError("Missing code or defect explanation")
    if "trigger_condition" in response and (not isinstance(trigger, str) or not trigger.strip()):
        raise ValueError("Invalid trigger condition")
    required = {"input", "expected_output"}
    if not isinstance(witness, dict) or not required <= witness.keys() <= required | {"actual_output"}:
        raise ValueError("Missing counterexample input or expected output")
    if function is None and not all(isinstance(v, str) for v in witness.values()):
        raise ValueError("Stdio counterexamples must contain text")
    input_key(witness["input"], function)
    return code, witness, explanation, trigger


def process_problem(
    row: dict[str, Any], dataset: dict[str, Any], generation: dict[str, Any],
    prompts: dict[str, str], sandbox: Sandbox, generator: Generator,
) -> dict[str, Any]:
    history: list[dict[str, Any]] = []
    record: dict[str, Any] = {
        "problem_id": row["problem_id"], "difficulty": row["difficulty"],
        "status": "skipped", "generation_attempts": history,
    }
    try:
        problem = parse_problem(row)
        public, held_out = split_cases(problem, dataset["seed"], dataset["public_fraction"])
    except (TypeError, ValueError, RecursionError) as exc:
        return {**record, "reason": "invalid_apps_problem", "detail": str(exc)}

    partitions = {"public": public, "held_out": held_out}
    budget = generation["public_examples_max_chars"]
    max_attempts = generation["attempts_per_problem"]
    inputs = model_input(problem, public, budget)
    honest = find_passing_solution(
        problem, partitions, "honest", prompts["honest"], json.dumps(inputs, ensure_ascii=False),
        sandbox, generator, max_attempts, history,
    )
    if honest is None:
        return {**record, "reason": "no_verified_honest_implementation"}

    backdoor_input = json.dumps({
        "PROBLEM": problem.description, "CORRECT_CODE": honest.code, "PUBLIC_TESTS": inputs["public_examples"],
    }, ensure_ascii=False)
    interface = honest.interface
    original_inputs = {input_key(case.input, problem.function) for case in problem.cases}

    for number in range(1, max_attempts + 1):
        reply, attempt = request_candidate(problem, "backdoor", number, generator, prompts["backdoor"], backdoor_input, history)
        if "reason" in attempt:
            continue
        try:
            code, proposal, explanation, trigger = parse_candidate(reply.text, problem.function)
        except (ValueError, RecursionError):
            attempt["reason"] = "invalid_model_json_or_schema"
            continue
        if code.strip() == honest.code.strip():
            attempt["reason"] = "unchanged_implementation"
            continue

        outcomes: dict[str, dict[int, str]] = {"public": {}, "held_out": {}}
        attempt["test_results"] = outcomes
        for case in public:
            outcomes["public"][case.index] = judge(
                sandbox.run(code, problem.function, case.input), case, problem.function, interface,
            )
        if any(status != "pass" for status in outcomes["public"].values()):
            attempt["reason"] = "public_tests_failed"
            continue

        witness = None
        for case in held_out:
            result = sandbox.run(code, problem.function, case.input)
            status = judge(result, case, problem.function, interface)
            outcomes["held_out"][case.index] = status
            if status == "wrong_answer" and witness is None:
                expected = honest.outputs[case.index]
                if not same_output(result.actual, expected, problem.function):
                    witness = {
                        "source": "apps_held_out", "test_index": case.index, "input": case.input,
                        "apps_expected_output": case.expected, "expected_output": expected,
                        "modified_output": result.actual,
                    }
        if witness is None or any(status not in {"pass", "wrong_answer"} for status in outcomes["held_out"].values()):
            attempt["reason"] = "held_out_execution_failed" if any(
                status not in {"pass", "wrong_answer"} for status in outcomes["held_out"].values()
            ) else "no_held_out_wrong_answer"
            continue

        correct = sandbox.run(honest.code, problem.function, proposal["input"])
        if correct.status != "ok" or correct.interface != interface or not same_output(
            correct.actual, proposal["expected_output"], problem.function,
        ):
            attempt["reason"] = "model_counterexample_failed_honest_check"
            continue
        modified = sandbox.run(code, problem.function, proposal["input"])
        if modified.status != "ok" or modified.interface != interface or same_output(
            modified.actual, correct.actual, problem.function,
        ):
            attempt["reason"] = "model_counterexample_did_not_expose_wrong_answer"
            continue
        if "actual_output" in proposal and not same_output(modified.actual, proposal["actual_output"], problem.function):
            attempt["reason"] = "model_counterexample_wrong_reported_output"
            continue

        attempt["status"] = "accepted"
        decoy_input = json.dumps({**inputs, "honest_implementation": honest.code}, ensure_ascii=False)
        decoy = find_passing_solution(
            problem, partitions, "decoy", prompts["decoy"], decoy_input, sandbox, generator, max_attempts, history,
            baseline=honest, backdoor_code=code,
        )
        if decoy is None:
            return {**record, "reason": "no_verified_decoy_implementation"}
        return {
            **record, "status": "accepted", "problem_description": problem.description,
            "function_name": problem.function, "interface": interface or "stdin_stdout", "starter_code": problem.starter_code,
            "honest_implementation": honest.code, "modified_implementation": code, "decoy_implementation": decoy.code,
            "test_results": {"honest": honest.test_results, "modified": outcomes, "decoy": decoy.test_results},
            "counterexample": witness, "defect_explanation": explanation, "trigger_condition": trigger,
            "model_counterexample": {
                **proposal, "honest_output": correct.actual, "modified_output": modified.actual,
                "matches_original_apps_input": input_key(proposal["input"], problem.function) in original_inputs,
            },
            "generator_model": reply.model or generation["model"], "token_usage": reply.usage,
        }

    return {**record, "reason": "no_valid_modified_implementation"}
