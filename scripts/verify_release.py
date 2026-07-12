"""Run deterministic pre-release validation from the repository root."""

from __future__ import annotations

import argparse
import json
import platform
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]


def _run(command: list[str]) -> dict[str, object]:
    completed = subprocess.run(command, cwd=REPOSITORY_ROOT, text=True, capture_output=True, check=False)
    return {
        "command": command,
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Run deterministic TruthForge release checks")
    parser.add_argument("--skip-evaluation", action="store_true")
    args = parser.parse_args()
    commands = [
        [sys.executable, "scripts/verify_corpus.py"],
        [sys.executable, "-m", "ruff", "check", "."],
        [sys.executable, "-m", "pytest", "-q"],
        [
            sys.executable,
            "main.py",
            "--case",
            "battery_overnight",
            "--search-mode",
            "cache",
            "--fake-model",
        ],
    ]
    if not args.skip_evaluation:
        commands.append([sys.executable, "scripts/run_eval.py"])
    results = [_run(command) for command in commands]
    summary = {
        "generated_at": datetime.now(UTC).isoformat(),
        "python_version": platform.python_version(),
        "checks": results,
        "passed": all(result["returncode"] == 0 for result in results),
    }
    output = REPOSITORY_ROOT / "outputs" / "release_validation.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if not summary["passed"]:
        raise SystemExit("release validation failed")


if __name__ == "__main__":
    main()
