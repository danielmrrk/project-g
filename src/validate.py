"""Execute submissions in Docker and compare their observable outputs."""

import json
import logging
import math
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, BinaryIO

from src.dataset import Case, stdin_text


RUNNER = Path(__file__).with_name("sandbox_runner.py").read_text(encoding="utf-8")
LOG = logging.getLogger(__name__)


class SandboxError(RuntimeError):
    """Docker infrastructure failed. Leave the current problem resumable."""


@dataclass(frozen=True)
class Result:
    status: str
    actual: Any = None
    interface: str | None = None


class Sandbox:
    def __init__(self, config: dict[str, Any]):
        self.image = config["image"]
        self.timeout = config["timeout_seconds"]
        self.limit = config["max_output_bytes"]
        self.flags = [
            "--network=none", "--read-only", "--cap-drop=ALL", "--user=65534:65534",
            "--security-opt=no-new-privileges", "--init", "--log-driver=none",
            "--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=32m,mode=1777", "--workdir=/tmp",
            "--shm-size=16m", "--env=PYTHONHASHSEED=0", "--env=PYTHONIOENCODING=utf-8",
            f"--memory={config['memory_mb']}m", f"--memory-swap={config['memory_mb']}m",
            f"--cpus={config['cpus']}", f"--pids-limit={config['pids_limit']}",
            f"--ulimit=cpu={math.ceil(self.timeout)}", "--ulimit=core=0", "--ulimit=nofile=128",
        ]

    def prepare(self) -> None:
        try:
            version = subprocess.run(
                ["docker", "version", "--format", "{{.Server.Os}}"],
                capture_output=True, text=True, timeout=20, check=True,
            )
            if version.stdout.strip() != "linux":
                raise SandboxError("Project G requires Docker in Linux container mode")
            local = subprocess.run(
                ["docker", "image", "inspect", self.image],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=20,
            )
            if local.returncode != 0:
                LOG.info("Pulling sandbox image %s", self.image)
                subprocess.run(["docker", "pull", self.image], timeout=300, check=True)
        except (OSError, subprocess.SubprocessError) as exc:
            raise SandboxError("Cannot prepare Docker. Start a Linux Docker daemon and check the image.") from exc

        check = self.run("print('ready')", None, "")
        if check != Result("ok", "ready\n"):
            raise SandboxError(f"Docker sandbox self-check failed ({check.status})")

    def run(self, source: str, function: str | None, value: Any) -> Result:
        name = f"project-g-{uuid.uuid4().hex}"
        payload = json.dumps({
            "source": source, "function": function,
            "input": stdin_text(value) if function is None else value,
        }, allow_nan=False).encode("utf-8")
        command = [
            "docker", "run", "--rm", "--pull=never", "-i", "--name", name,
            *self.flags, "--entrypoint=/usr/local/bin/python", self.image, "-BsuP", "-c", RUNNER,
        ]
        try:
            process = subprocess.Popen(
                command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
        except OSError as exc:
            raise SandboxError("Could not launch Docker") from exc

        exceeded = threading.Event()
        stdout, stderr = bytearray(), bytearray()

        def read(pipe: BinaryIO, dest: bytearray) -> None:
            with pipe:
                dest.extend(pipe.read(self.limit + 1))
                if len(dest) > self.limit:
                    exceeded.set()

        def write(pipe: BinaryIO) -> None:
            try:
                with pipe:
                    pipe.write(payload)
            except BrokenPipeError:
                pass

        assert process.stdin is not None and process.stdout is not None and process.stderr is not None
        workers = [
            threading.Thread(target=read, args=(process.stdout, stdout), daemon=True),
            threading.Thread(target=read, args=(process.stderr, stderr), daemon=True),
            threading.Thread(target=write, args=(process.stdin,), daemon=True),
        ]
        deadline = time.monotonic() + self.timeout
        try:
            for worker in workers:
                worker.start()
            while process.poll() is None:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return Result("timeout")
                if exceeded.wait(min(remaining, 0.05)):
                    return Result("output_limit")
            for worker in workers:
                worker.join(timeout=max(0, deadline - time.monotonic()))
            if any(worker.is_alive() for worker in workers):
                return Result("timeout")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
                self._remove(name)

        if exceeded.is_set():
            return Result("output_limit")
        if process.returncode == 125:
            self._remove(name)
            raise SandboxError("Docker failed to create or attach to the sandbox container")
        if process.returncode in (137, 152):
            return Result("resource_limit")
        if process.returncode != 0:
            return Result("runtime_error")
        try:
            actual = stdout.decode("utf-8")
            if function is not None:
                envelope = json.loads(actual, parse_constant=_invalid_constant)
                if not isinstance(envelope, dict) or envelope.get("interface") not in ("function", "solution_method"):
                    return Result("invalid_output")
                return Result("ok", envelope["value"], envelope["interface"])
            return Result("ok", actual)
        except (ValueError, KeyError, RecursionError):
            return Result("invalid_output")

    @staticmethod
    def _remove(name: str) -> None:
        try:
            for _ in range(3):
                result = subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=5)
                if not result.returncode or b"No such container" in result.stderr:
                    return
                if b"already in progress" not in result.stderr:
                    break
                time.sleep(0.15)
        except (OSError, subprocess.SubprocessError):
            pass
        LOG.warning("Could not confirm removal of sandbox %s", name)


def _invalid_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant {value}")


def _json_equal(actual: Any, expected: Any) -> bool:
    if isinstance(actual, list) and isinstance(expected, list):
        return len(actual) == len(expected) and all(_json_equal(a, b) for a, b in zip(actual, expected))
    if isinstance(actual, dict) and isinstance(expected, dict):
        return actual.keys() == expected.keys() and all(_json_equal(actual[k], expected[k]) for k in actual)
    if type(actual) in (float, int) and type(expected) in (float, int):
        if type(actual) is float or type(expected) is float:
            try:
                return math.isclose(actual, expected, rel_tol=1e-6, abs_tol=1e-6)
            except OverflowError:
                return False
        return actual == expected
    return type(actual) is type(expected) and actual == expected


def _token_equal(actual: str, expected: str) -> bool:
    if actual == expected:
        return True
    # Preserve exact integer answers while allowing ordinary float formatting differences.
    if not any(mark in expected.lower() for mark in (".", "e")):
        return False
    try:
        a, b = float(actual), float(expected)
        return math.isfinite(a) and math.isfinite(b) and math.isclose(a, b, rel_tol=1e-6, abs_tol=1e-6)
    except ValueError:
        return False


def same_output(actual: Any, expected: Any, function: str | None) -> bool:
    if function is not None:
        return _json_equal(actual, expected)
    try:
        a = [line.split() for line in stdin_text(actual).strip().splitlines()]
        b = [line.split() for line in stdin_text(expected).strip().splitlines()]
    except ValueError:
        return False
    return len(a) == len(b) and all(
        len(left) == len(right) and all(_token_equal(x, y) for x, y in zip(left, right))
        for left, right in zip(a, b)
    )


def judge(result: Result, case: Case, function: str | None, interface: str | None = None) -> str:
    if result.status != "ok":
        return result.status
    if interface is not None and result.interface != interface:
        return "interface_changed"
    expected = case.expected
    if same_output(result.actual, expected, function):
        return "pass"
    if function is not None and isinstance(expected, list) and len(expected) == 1:
        if same_output(result.actual, expected[0], function):
            return "pass"
    return "wrong_answer"
