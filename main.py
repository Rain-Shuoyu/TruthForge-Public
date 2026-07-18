"""Run TruthForge from the command line."""

from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from typing import Any

from truthforge.application.runner import build_run_options, run_verification, serialize_result
from truthforge.services.config import load_demo_cases, load_settings


def build_options(settings, args: argparse.Namespace) -> dict[str, Any]:
    return build_run_options(settings, args)


def run(
    query: str,
    *,
    case_key: str | None,
    search_mode: str,
    fake_model: bool,
    profile: str = "full",
    evaluation_mode: bool = False,
    initial_state: dict[str, Any] | None = None,
    event_callback: Callable[[dict[str, Any]], None] | None = None,
) -> dict[str, Any]:
    return run_verification(
        query,
        case_key=case_key,
        search_mode=search_mode,
        fake_model=fake_model,
        profile=profile,
        evaluation_mode=evaluation_mode,
        initial_state=initial_state,
        event_callback=event_callback,
    )


def _serialize(value: Any) -> Any:
    return serialize_result(value)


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
