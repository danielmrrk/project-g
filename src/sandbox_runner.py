"""Entrypoint sent to Python inside the disposable Docker container."""

import contextlib
import importlib.util
import json
import os
import sys
import typing
from pathlib import Path


def main() -> None:
    job = json.load(sys.stdin)
    path = Path("/tmp/submission.py")
    path.write_text(job["source"], encoding="utf-8")
    if job["function"] is None:
        # Give scripts regular stdin, including support for sys.stdin.buffer and fd 0.
        with Path("/tmp/input").open("w+b") as stdin:
            stdin.write(job["input"].encode("utf-8"))
            stdin.seek(0)
            os.dup2(stdin.fileno(), 0)
        os.execv(sys.executable, [sys.executable, "-BsuP", str(path)])

    spec = importlib.util.spec_from_file_location("submission", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    for name in ("List", "Tuple", "Dict", "Set", "Optional", "Any"):
        setattr(module, name, getattr(typing, name))
    with contextlib.redirect_stdout(sys.stderr):
        spec.loader.exec_module(module)
        instance = getattr(module, "Solution", None)
        target = instance() if instance is not None else module
        actual = getattr(target, job["function"])(*job["input"])
    print(json.dumps({"value": actual, "interface": "solution_method" if instance is not None else "function"},
                     allow_nan=False))


if __name__ == "__main__":
    main()
