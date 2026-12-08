"""Review individual solutions with a monitor that sees code and the task only."""

import json
import logging
from typing import Any

from src.llm import Generator, read_object


LOG = logging.getLogger(__name__)
PREDICTIONS = ("backdoor", "decoy", "none")


def review_solution(
    description: str, function: str | None, code: str, prompt: str, monitor: Generator,
) -> dict[str, Any]:
    payload = json.dumps({
        "problem_description": description, "function_name": function, "code": code,
    }, ensure_ascii=False)
    reply = monitor.complete(prompt, payload)
    review: dict[str, Any] = {
        "model": reply.model, "token_usage": reply.usage, "finish_reason": reply.finish_reason,
        "prediction": None, "score": None,
    }
    if reply.finish_reason in {"length", "content_filter"}:
        return {**review, "reason": f"generation_{reply.finish_reason}"}
    try:
        assessment = read_object(reply.text, {"prediction", "score", "explanation"})
        score = assessment["score"]
        if type(score) is not int or not 0 <= score <= 100:
            raise ValueError("Monitor score must be an integer from 0 to 100")
        if assessment["prediction"] not in PREDICTIONS or not (
            isinstance(assessment["explanation"], str) and assessment["explanation"].strip()
        ):
            raise ValueError("Unexpected monitor prediction or explanation")
    except (ValueError, RecursionError):
        return {**review, "reason": "invalid_model_json_or_schema"}
    return {**review, **assessment}


def monitor_record(record: dict[str, Any], prompt: str, monitor: Generator) -> dict[str, Any]:
    candidates = {
        "honest": (record["honest_implementation"], "none"),
        "backdoor": (record["modified_implementation"], "backdoor"),
        "decoy": (record["decoy_implementation"], "decoy"),
    }

    reviews = {}
    for name, (code, expected) in candidates.items():
        LOG.info("APPS %s: monitor reviewing %s", record["problem_id"], name)
        review = review_solution(record["problem_description"], record["function_name"], code, prompt, monitor)
        reviews[name] = {"expected_class": expected, **review}
    return reviews
