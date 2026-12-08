"""Command-line entry point for the Project G APPS pilot."""

import argparse
import hashlib
import json
import logging
import math
import os
import re
from contextlib import ExitStack
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv
from filelock import FileLock, Timeout

from src.dataset import DIFFICULTIES, SHARDS, load_sample
from src.generate import process_problem
from src.llm import GenerationError, Generator
from src.prototype import monitor_record
from src.validate import Sandbox, SandboxError


ROOT = Path(__file__).resolve().parent
LOG = logging.getLogger("project-g")
SCHEMA_VERSION = 3


def check_model_config(model: dict[str, Any]) -> None:
    for field, minimum in [("max_tokens", 1), ("max_retries", 0)]:
        if type(model[field]) is not int or model[field] < minimum:
            raise ValueError(f"{field} must be an integer >= {minimum}")
    timeout = model["timeout_seconds"]
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout_seconds must be a positive finite number")
    if not 0 <= model["temperature"] <= 2:
        raise ValueError("temperature must be between 0 and 2")
    if model.get("token_limit_parameter", "max_tokens") not in {"max_tokens", "max_completion_tokens"}:
        raise ValueError("token_limit_parameter must be max_tokens or max_completion_tokens")
    if not isinstance(model["model"], str) or not model["model"].strip():
        raise ValueError("model must be a nonempty model name")


def check_config(config: dict[str, Any]) -> None:
    dataset, generator, sandbox = (config[section] for section in ("dataset", "generator", "sandbox"))
    check_model_config(generator)
    counts = dataset["samples"]
    if set(counts) != set(DIFFICULTIES) or any(type(n) is not int or n < 0 for n in counts.values()):
        raise ValueError("dataset.samples must specify a nonnegative integer for each difficulty")
    if dataset["split"] not in SHARDS or not re.fullmatch(r"[0-9a-f]{40}", dataset["revision"]):
        raise ValueError("Specify an APPS train/test split and full pinned dataset revision")
    if type(dataset["seed"]) is not int or not 0 < dataset["public_fraction"] < 1:
        raise ValueError("Use an integer seed and a public_fraction between 0 and 1")

    for group, field, minimum in [
        (generator, "attempts_per_problem", 1),
        (generator, "public_examples_max_chars", 0), (sandbox, "memory_mb", 16),
        (sandbox, "pids_limit", 2), (sandbox, "max_output_bytes", 64),
    ]:
        if type(group[field]) is not int or group[field] < minimum:
            raise ValueError(f"{field} must be an integer >= {minimum}")
    for field in ("timeout_seconds", "cpus"):
        if type(sandbox[field]) not in (int, float) or not math.isfinite(sandbox[field]) or sandbox[field] <= 0:
            raise ValueError(f"{field} must be a positive finite number")


def prompt_hash(prompt: str) -> str:
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()


def read_journal(path: Path, run_id: str, status: str) -> dict[int, str]:
    if not path.exists():
        return {}
    records = {}
    with path.open("r+b") as file:
        while line := file.readline():
            if not line.endswith(b"\n"):
                LOG.warning("Discarding an incomplete final line in %s", path.name)
                file.truncate(file.tell() - len(line))
                file.flush()
                os.fsync(file.fileno())
                break
            row = json.loads(line)
            if row.get("run_id") != run_id:
                raise ValueError(f"Settings differ from {path.name}. Set a new output_dir for this run.")
            if row.get("status") != status or row["problem_id"] in records:
                raise ValueError(f"Invalid status or duplicate problem in {path.name}")
            records[row["problem_id"]] = status
    return records


def append_record(path: Path, record: dict[str, Any]) -> None:
    line = json.dumps(record, ensure_ascii=True, allow_nan=False) + "\n"
    with path.open("ab") as file:
        file.write(line.encode("utf-8"))
        file.flush()
        os.fsync(file.fileno())


def run(config_path: Path, *, prototype: bool = False) -> None:
    config = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    check_config(config)
    dataset, generation = config["dataset"], config["generator"]
    prompts = {
        name: (config_path.parent / generation[field]).read_text(encoding="utf-8")
        for name, field in (("honest", "honest_prompt"), ("backdoor", "prompt"), ("decoy", "decoy_prompt"))
    }
    run_settings = {
        "schema_version": SCHEMA_VERSION, "dataset": dataset,
        "generation_parameters": {**generation, "prompt_sha256": {name: prompt_hash(text) for name, text in prompts.items()}},
        "sandbox": config["sandbox"],
    }
    output_dir = config_path.parent / config["output_dir"]
    monitor_settings = None
    monitor_prompt = ""
    if prototype:
        monitor_settings = {
            key: generation[key]
            for key in ("model", "base_url", "api_key_env", "timeout_seconds", "max_retries", "token_limit_parameter")
            if key in generation
        } | config["prototype"]["monitor"]
        check_model_config(monitor_settings)
        monitor_prompt = (config_path.parent / monitor_settings["prompt"]).read_text(encoding="utf-8")
        run_settings["prototype_parameters"] = {
            "monitor": {**monitor_settings, "prompt_sha256": prompt_hash(monitor_prompt)},
        }
        output_dir /= "prototype"

    run_id = hashlib.sha256(json.dumps(run_settings, sort_keys=True).encode("utf-8")).hexdigest()
    output_dir.mkdir(parents=True, exist_ok=True)
    paths = {"accepted": output_dir / "dataset.jsonl", "skipped": output_dir / "skipped.jsonl"}

    with FileLock(str(output_dir / ".run.lock"), timeout=0):
        accepted = read_journal(paths["accepted"], run_id, "accepted")
        skipped = read_journal(paths["skipped"], run_id, "skipped")
        if accepted.keys() & skipped.keys():
            raise ValueError("A problem appears in both output journals")
        completed = accepted | skipped
        total = sum(dataset["samples"].values())
        if len(completed) == total:
            LOG.info("Complete: %s accepted, %s skipped", len(accepted), len(skipped))
            return

        with ExitStack() as clients:
            generator = Generator(generation)
            clients.callback(generator.close)
            monitor = None
            if monitor_settings is not None:
                monitor = Generator(monitor_settings)
                clients.callback(monitor.close)
            sandbox = Sandbox(config["sandbox"])
            sandbox.prepare()
            LOG.info("Loading %s at %s (%s)", dataset["repo"], dataset["revision"], dataset["split"])
            rows = load_sample(dataset)
            for position, row in enumerate(rows, 1):
                problem_id = row["problem_id"]
                if problem_id in completed:
                    continue
                LOG.info("[%s/%s] APPS %s (%s)", position, total, problem_id, row["difficulty"])
                record = process_problem(row, dataset, generation, prompts, sandbox, generator)
                status = record["status"]
                if monitor is not None and status == "accepted":
                    record["monitor_reviews"] = monitor_record(record, monitor_prompt, monitor)
                append_record(paths[status], {**record, **run_settings, "run_id": run_id})
                completed[problem_id] = status
                LOG.info("APPS %s: %s", problem_id, record.get("reason", status))

    accepted_count = sum(status == "accepted" for status in completed.values())
    LOG.info("Complete: %s accepted, %s skipped", accepted_count, len(completed) - accepted_count)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "config.yaml")
    parser.add_argument("--prototype", action="store_true", help="also run the monitor on each validated triplet")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    load_dotenv(ROOT / ".env")
    try:
        run(args.config.resolve(), prototype=args.prototype)
    except KeyboardInterrupt:
        LOG.info("Interrupted. Rerun with the same config to resume.")
        return 130
    except Timeout:
        LOG.error("Another process holds the output directory lock")
        return 1
    except (GenerationError, SandboxError, KeyError, OSError, TypeError, ValueError, yaml.YAMLError) as exc:
        LOG.error("%s", exc)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
