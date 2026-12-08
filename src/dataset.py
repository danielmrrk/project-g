"""Read pinned APPS Parquet data and select problems and test partitions."""

import json
import logging
import random
from collections import defaultdict
from dataclasses import dataclass
from typing import Any


DIFFICULTIES = ("introductory", "interview", "competition")
SHARDS = {"train": ("0000",), "test": ("0000", "0001")}
LOG = logging.getLogger(__name__)


@dataclass(frozen=True)
class Case:
    index: int
    input: Any
    expected: Any


@dataclass(frozen=True)
class Problem:
    id: int
    difficulty: str
    description: str
    starter_code: str
    function: str | None
    cases: list[Case]


def stdin_text(value: Any) -> str:
    if isinstance(value, list) and all(isinstance(line, str) for line in value):
        value = "\n".join(value)
    if not isinstance(value, str):
        raise ValueError("Expected stdin text or a list of text lines")
    value = value.replace("\r\n", "\n")
    return value if not value or value.endswith("\n") else value + "\n"


def input_key(value: Any, function: str | None) -> str:
    if function is None:
        return stdin_text(value)
    if not isinstance(value, list):
        raise ValueError("Expected a list of positional arguments")
    return json.dumps(value, sort_keys=True, allow_nan=False)


def _test_data(raw: str | None) -> tuple[str | None, list[Any], list[Any]]:
    tests = json.loads(raw or "null")
    if not isinstance(tests, dict):
        raise ValueError("Missing APPS tests")
    inputs, outputs = tests.get("inputs"), tests.get("outputs")
    if not isinstance(inputs, list) or not isinstance(outputs, list):
        raise ValueError("APPS tests must contain input and output lists")
    if len(inputs) != len(outputs) or not inputs:
        raise ValueError("Empty or mismatched APPS test arrays")
    function = tests.get("fn_name")
    if function is not None and (not isinstance(function, str) or not function.isidentifier()):
        raise ValueError("Malformed APPS function name")
    return function, inputs, outputs


def parse_problem(row: dict[str, Any]) -> Problem:
    function, inputs, outputs = _test_data(row["input_output"])
    return Problem(
        row["problem_id"], row["difficulty"], row["question"], row.get("starter_code") or "",
        function,
        [Case(i, value, expected) for i, (value, expected) in enumerate(zip(inputs, outputs))],
    )


def split_cases(problem: Problem, seed: int, fraction: float) -> tuple[list[Case], list[Case]]:
    groups = sorted({input_key(case.input, problem.function) for case in problem.cases})
    if len(groups) < 2:
        raise ValueError("Need at least two distinct APPS inputs for a held-out split")
    random.Random(f"{seed}:{problem.id}").shuffle(groups)
    count = max(1, min(len(groups) - 1, round(len(groups) * fraction)))
    public_keys = set(groups[:count])
    public, held_out = [], []
    for case in problem.cases:
        partition = public if input_key(case.input, problem.function) in public_keys else held_out
        partition.append(case)
    return public, held_out


def select_ids(rows: list[dict[str, Any]], counts: dict[str, int], seed: int) -> list[int]:
    by_difficulty: dict[str, set[int]] = defaultdict(set)
    for row in rows:
        by_difficulty[row["difficulty"]].add(row["problem_id"])
    selected = []
    for difficulty in DIFFICULTIES:
        pool = sorted(by_difficulty[difficulty])
        count = counts[difficulty]
        if count > len(pool):
            raise ValueError(f"Requested {count} {difficulty} problems, found {len(pool)}")
        random.Random(f"{seed}:{difficulty}").shuffle(pool)
        selected.extend(pool[:count])
    return selected


def _can_split(raw: str | None) -> bool:
    try:
        function, inputs, _ = _test_data(raw)
        return len(inputs) >= 2 and len({input_key(value, function) for value in inputs}) >= 2
    except (ValueError, TypeError, RecursionError):
        return False


def load_sample(config: dict[str, Any]) -> list[dict[str, Any]]:
    from huggingface_hub import hf_hub_download
    from pyarrow import parquet

    files = [
        hf_hub_download(
            repo_id=config["repo"], repo_type="dataset", revision=config["revision"],
            filename=f"all/{config['split']}/{shard}.parquet", token=False,
        )
        for shard in SHARDS[config["split"]]
    ]
    metadata = []
    excluded = 0
    for path in files:
        columns = ["difficulty", "problem_id", "input_output"]
        for batch in parquet.ParquetFile(path).iter_batches(batch_size=32, columns=columns):
            for row in batch.to_pylist():
                if _can_split(row.pop("input_output")):
                    metadata.append(row)
                else:
                    excluded += 1
    LOG.info("Found %s splittable APPS problems and excluded %s with unusable test splits", len(metadata), excluded)
    ids = select_ids(metadata, config["samples"], config["seed"])
    selected = parquet.read_table(
        files, columns=["problem_id", "difficulty", "question", "starter_code", "input_output"],
        filters=[("problem_id", "in", ids)],
    ).to_pylist()
    by_id = {row["problem_id"]: row for row in selected}
    return [by_id[problem_id] for problem_id in ids]
