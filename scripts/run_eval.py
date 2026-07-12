"""Run reproducible frozen evaluations across all ablation profiles."""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import platform
import subprocess
import sys
import time
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT))

from main import run  # noqa: E402
from truthforge.services.config import load_settings  # noqa: E402

PROFILES = ("full", "no_reflection", "no_memory", "single_agent")
EVALUATION_PROTOCOL_VERSION = "6-case-v2"


def _events(run_id: str, settings) -> list[dict[str, Any]]:
    path = settings.code_root / "outputs" / "logs" / f"{run_id}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _digest(path: Path) -> str:
    return f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"


def _git_revision() -> str | None:
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=REPOSITORY_ROOT, text=True
        ).strip()
    except (OSError, subprocess.CalledProcessError):
        return None


def _evaluation_metadata(settings, cases: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "protocol_version": EVALUATION_PROTOCOL_VERSION,
        "generated_at": datetime.now(UTC).isoformat(),
        "fixture_count": len(cases),
        "profiles": list(PROFILES),
        "execution_conditions": {
            "model_name": "fake",
            "search_mode": "cache",
            "memory_commit_enabled": False,
            "runs_per_case_profile": 1,
        },
        "git_revision": _git_revision(),
        "python_version": platform.python_version(),
        "config_hashes": {
            "agent_prompts": _digest(settings.code_root / "config" / "agent_prompts.yaml"),
            "model_config": _digest(settings.code_root / "config" / "model_config.yaml"),
            "source_rules": _digest(settings.code_root / "config" / "source_rules.yaml"),
            "source_manifest": _digest(settings.code_root / "data" / "source_manifest.yaml"),
            "frozen_cases": _digest(settings.code_root / "data" / "eval_cases" / "frozen_cases.json"),
        },
        "environment": {
            "conda_default_env": os.getenv("CONDA_DEFAULT_ENV"),
            "platform": platform.platform(),
        },
        "interpretation": (
            "此结果用于固定 fake-model/cache 条件下的回归与架构对比，不构成真实模型、"
            "联网搜索或真实世界泛化能力的评测结论。"
        ),
    }


def _row(
    case: dict[str, Any],
    profile: str,
    result: dict[str, Any],
    events: list[dict[str, Any]],
    duration_ms: int,
) -> dict[str, Any]:
    valid_fact_ids = {
        fact_id
        for evidence in result["evidence_pool"]
        if evidence["status"] == "valid"
        for fact_id in evidence["fact_ids"]
    }
    required_fact_ids = set(case["required_fact_ids"])
    fact_coverage = (
        round(len(valid_fact_ids & required_fact_ids) / len(required_fact_ids), 3)
        if required_fact_ids
        else None
    )
    model_calls = sum(
        event["event_type"] == "model_call" and event["status"] == "started" for event in events
    )
    tool_calls = sum(event["event_type"] == "tool_call" for event in events)
    initial = result.get("initial_verdict") or {}
    final = result["final_verdict"]
    memory_routes = [
        event
        for event in events
        if event["event_type"] == "route" and event.get("node") == "evidence"
    ]
    memory_plan_changed = any(event.get("memory_ids") for event in memory_routes)
    report_path = str(REPOSITORY_ROOT / "outputs" / "reports" / f"{result['run_id']}.md")
    return {
        "protocol_version": EVALUATION_PROTOCOL_VERSION,
        "case_id": case["id"],
        "profile": profile,
        "model_name": "fake",
        "search_mode": "cache",
        "label": final["label"],
        "expected_label": case["expected_labels"][0],
        "label_correct": final["label"] in case["expected_labels"],
        "fact_coverage": fact_coverage,
        "fact_coverage_applicable": fact_coverage is not None,
        "citation_complete": result["citation_guard_passed"],
        "llm_calls": model_calls,
        "tool_calls": tool_calls,
        "duration_ms": duration_ms,
        "evidence_count": len(result["evidence_pool"]),
        "memory_hit_count": len(result["memory_hits"]),
        "memory_plan_changed": memory_plan_changed,
        "revision_count": result["revision_count"],
        "red_team_triggered": any(event.get("agent_id") == "red_team" for event in events),
        "initial_label": initial.get("label"),
        "final_label": final["label"],
        "verdict_changed": initial.get("label") not in {None, final["label"]},
        "revision_summary_present": bool(final.get("revision_summary")),
        "status": result["status"],
        "run_id": result["run_id"],
        "output_path": report_path,
    }


def _macro_label_recall(profile_rows: list[dict[str, Any]]) -> float:
    expected_labels = {row["expected_label"] for row in profile_rows}
    recalls = []
    for label in expected_labels:
        matching = [row for row in profile_rows if row["expected_label"] == label]
        recalls.append(sum(row["label_correct"] for row in matching) / len(matching))
    return round(sum(recalls) / len(recalls), 3) if recalls else 0.0


def _summary(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[row["profile"]].append(row)
    return [
        {
            "protocol_version": EVALUATION_PROTOCOL_VERSION,
            "profile": profile,
            "case_count": len(profile_rows),
            "completion_rate": round(
                sum(row["status"] == "completed" for row in profile_rows) / len(profile_rows), 3
            ),
            "label_correct_count": sum(row["label_correct"] for row in profile_rows),
            "macro_label_recall": _macro_label_recall(profile_rows),
            "fact_coverage_case_count": sum(row["fact_coverage_applicable"] for row in profile_rows),
            "average_fact_coverage": round(
                sum(row["fact_coverage"] for row in profile_rows if row["fact_coverage"] is not None)
                / max(1, sum(row["fact_coverage_applicable"] for row in profile_rows)),
                3,
            ),
            "citation_guard_pass_rate": round(
                sum(row["citation_complete"] for row in profile_rows) / len(profile_rows), 3
            ),
            "average_llm_calls": round(
                sum(row["llm_calls"] for row in profile_rows) / len(profile_rows), 2
            ),
            "average_tool_calls": round(
                sum(row["tool_calls"] for row in profile_rows) / len(profile_rows), 2
            ),
            "average_duration_ms": round(
                sum(row["duration_ms"] for row in profile_rows) / len(profile_rows), 2
            ),
            "red_team_trigger_count": sum(row["red_team_triggered"] for row in profile_rows),
            "verdict_change_count": sum(row["verdict_changed"] for row in profile_rows),
            "revision_summary_count": sum(row["revision_summary_present"] for row in profile_rows),
            "memory_hit_count": sum(row["memory_hit_count"] for row in profile_rows),
            "memory_plan_changed_count": sum(row["memory_plan_changed"] for row in profile_rows),
        }
        for profile, profile_rows in grouped.items()
    ]


def evaluate(
    *, profiles: tuple[str, ...] = PROFILES
) -> tuple[list[dict[str, Any]], list[dict[str, Any]], dict[str, Any]]:
    settings = load_settings()
    cases = json.loads(
        (settings.code_root / "data" / "eval_cases" / "frozen_cases.json").read_text(
            encoding="utf-8"
        )
    )
    rows: list[dict[str, Any]] = []
    for profile in profiles:
        for case in cases:
            started = time.monotonic()
            result = run(
                case["query"],
                case_key=case.get("case_key"),
                search_mode="cache",
                fake_model=True,
                profile=profile,
                evaluation_mode=True,
            )
            rows.append(
                _row(
                    case,
                    profile,
                    result,
                    _events(result["run_id"], settings),
                    round((time.monotonic() - started) * 1000),
                )
            )
    summary = _summary(rows)
    metadata = _evaluation_metadata(settings, cases)
    metadata["profile_case_counts"] = dict(Counter(row["profile"] for row in rows))
    output_dir = settings.code_root / "outputs" / "eval"
    output_dir.mkdir(parents=True, exist_ok=True)
    for profile in profiles:
        (output_dir / f"{profile}_results.json").write_text(
            json.dumps([row for row in rows if row["profile"] == profile], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
    with (output_dir / "summary.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(summary[0]))
        writer.writeheader()
        writer.writerows(summary)
    (output_dir / "metadata.json").write_text(
        json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    return rows, summary, metadata


def main() -> None:
    parser = argparse.ArgumentParser(description="Run TruthForge frozen ablation evaluation")
    parser.add_argument("--profile", choices=PROFILES, action="append")
    args = parser.parse_args()
    rows, summary, metadata = evaluate(profiles=tuple(args.profile or PROFILES))
    print(json.dumps({"rows": rows, "summary": summary, "metadata": metadata}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
