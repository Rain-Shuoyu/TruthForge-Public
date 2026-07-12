"""Run TruthForge from the command line."""

from __future__ import annotations

import argparse
import json
import uuid
from typing import Any

from truthforge.graph import build_graph, create_dependencies
from truthforge.memory import create_checkpointer, initialize_data
from truthforge.services.config import load_demo_cases, load_settings
from truthforge.services.run_profiles import get_profile


def build_options(settings, args: argparse.Namespace) -> dict[str, Any]:
    cases = load_demo_cases()
    case = cases.get(args.case, {}) if args.case else {}
    profile = get_profile(args.profile, evaluation_mode=args.evaluation_mode)
    return {
        "case_key": args.case,
        "search_mode": args.search_mode or settings.search_mode,
        "max_search_steps_per_claim": settings.max_search_steps_per_claim,
        "max_web_calls_per_claim": settings.max_web_calls_per_claim,
        "max_revision_count": settings.max_revision_count,
        "max_total_graph_steps": settings.max_total_graph_steps,
        "rag_top_k": settings.rag_top_k,
        "allowed_source_ids": (
            list(case["allowed_source_ids"]) if args.case and "allowed_source_ids" in case else None
        ),
        "memory_top_k": settings.memory_top_k,
        "fake_model": args.fake_model,
        "profile": profile.name,
        "enable_reflection": profile.enable_reflection,
        "enable_case_memory": profile.enable_case_memory,
        "memory_commit_enabled": profile.memory_commit_enabled,
        "run_mode": profile.run_mode,
        "evaluation_mode": args.evaluation_mode,
    }


def run(
    query: str,
    *,
    case_key: str | None,
    search_mode: str,
    fake_model: bool,
    profile: str = "full",
    evaluation_mode: bool = False,
) -> dict[str, Any]:
    settings = load_settings()
    initialize_data(settings)
    run_id = str(uuid.uuid4())
    thread_id = f"thread_{run_id}"
    options = build_options(
        settings,
        argparse.Namespace(
            case=case_key,
            search_mode=search_mode,
            fake_model=fake_model,
            profile=profile,
            evaluation_mode=evaluation_mode,
        ),
    )
    deps = create_dependencies(settings, run_id=run_id, thread_id=thread_id, fake_model=fake_model)
    checkpointer = create_checkpointer(settings.runtime_dir / "checkpoints.sqlite3")
    graph = build_graph(deps, checkpointer=checkpointer)
    state = graph.invoke(
        {
            "run_id": run_id,
            "thread_id": thread_id,
            "user_query": query,
            "run_options": options,
        },
        {
            "configurable": {"thread_id": thread_id},
            "recursion_limit": options["max_total_graph_steps"],
        },
    )
    serializable = _serialize(state)
    output_dir = settings.code_root / "outputs" / "reports"
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / f"{run_id}.json").write_text(
        json.dumps(serializable, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output_dir / f"{run_id}.md").write_text(state["full_report"], encoding="utf-8")
    return serializable


def _serialize(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return _serialize(value.model_dump(mode="json"))
    if isinstance(value, dict):
        return {key: _serialize(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_serialize(item) for item in value]
    return value


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run the TruthForge multi-agent verifier")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--query", help="传闻或待核查主张")
    source.add_argument("--case", help="config/demo_cases.yaml 中的 Demo 案例")
    parser.add_argument("--search-mode", choices=["cache", "live", "auto", "off"], default=None)
    parser.add_argument("--fake-model", action="store_true", help="使用确定性离线模型")
    parser.add_argument(
        "--profile",
        choices=["full", "no_reflection", "no_memory", "single_agent"],
        default="full",
        help="运行配置，用于消融对比",
    )
    parser.add_argument("--evaluation-mode", action="store_true", help="评测时禁用长期记忆写回")
    parser.add_argument("--json", action="store_true", help="输出完整结构化结果")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.case:
        cases = load_demo_cases()
        if args.case not in cases:
            raise SystemExit(f"未知 Demo 案例：{args.case}")
        case = cases[args.case]
        query = str(case["query"])
        search_mode = args.search_mode or str(case.get("search_mode", "cache"))
    else:
        query = args.query
        search_mode = args.search_mode or load_settings().search_mode
    result = run(
        query,
        case_key=args.case,
        search_mode=search_mode,
        fake_model=args.fake_model,
        profile=args.profile,
        evaluation_mode=args.evaluation_mode,
    )
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(result["full_report"])
        print(f"\n运行 ID：{result['run_id']}")


if __name__ == "__main__":
    main()
