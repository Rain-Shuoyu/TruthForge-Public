"""Verification run use case and artifact persistence."""

from __future__ import annotations

import json
import uuid
from collections.abc import Callable
from types import SimpleNamespace
from typing import Any

from truthforge.graph import build_graph, create_dependencies
from truthforge.memory import create_checkpointer, initialize_data
from truthforge.services.config import Settings, load_demo_cases, load_settings
from truthforge.services.run_profiles import get_profile

_INITIAL_STATE_CONTROL_KEYS = {
    "evidence_finished_claim_ids",
    "forced_evidence_claim_ids",
    "forced_web_calls",
    "web_calls",
}


def _initial_controls(
    initial_state: dict[str, Any] | None, *, evaluation_mode: bool
) -> dict[str, Any]:
    if not initial_state:
        return {}
    if not evaluation_mode:
        raise ValueError("initial_state is only available in evaluation mode")
    unknown = set(initial_state) - _INITIAL_STATE_CONTROL_KEYS
    if unknown:
        raise ValueError(f"initial_state contains unsupported keys: {', '.join(sorted(unknown))}")
    return {key: initial_state[key] for key in _INITIAL_STATE_CONTROL_KEYS & initial_state.keys()}


def build_run_options(settings: Settings, args) -> dict[str, Any]:
    cases = load_demo_cases()
    case = cases.get(args.case, {}) if args.case else {}
    profile = get_profile(args.profile, evaluation_mode=args.evaluation_mode)
    return {
        "case_key": args.case,
        "search_mode": args.search_mode or settings.search_mode,
        "max_search_steps_per_claim": settings.max_search_steps_per_claim,
        "max_web_calls_per_claim": settings.max_web_calls_per_claim,
        "max_forced_web_calls_per_claim": settings.max_forced_web_calls_per_claim,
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


def serialize_result(value: Any) -> Any:
    if hasattr(value, "model_dump"):
        return serialize_result(value.model_dump(mode="json"))
    if isinstance(value, dict):
        return {key: serialize_result(item) for key, item in value.items()}
    if isinstance(value, list):
        return [serialize_result(item) for item in value]
    return value


def persist_run_artifacts(settings: Settings, run_id: str, state: dict[str, Any]) -> None:
    output_dir = settings.code_root / "outputs" / "reports"
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / f"{run_id}.json").write_text(
        json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (output_dir / f"{run_id}.md").write_text(state["full_report"], encoding="utf-8")


def run_verification(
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
    settings = load_settings()
    initialize_data(settings)
    run_id = str(uuid.uuid4())
    thread_id = f"thread_{run_id}"
    options = build_run_options(
        settings,
        SimpleNamespace(
            case=case_key,
            search_mode=search_mode,
            fake_model=fake_model,
            profile=profile,
            evaluation_mode=evaluation_mode,
        ),
    )
    dependencies = create_dependencies(
        settings,
        run_id=run_id,
        thread_id=thread_id,
        fake_model=fake_model,
        event_callback=event_callback,
    )
    checkpointer = create_checkpointer(settings.runtime_dir / "checkpoints.sqlite3")
    graph = build_graph(dependencies, checkpointer=checkpointer)
    invocation_state = {
        **_initial_controls(initial_state, evaluation_mode=evaluation_mode),
        "run_id": run_id,
        "thread_id": thread_id,
        "user_query": query,
        "run_options": options,
    }
    state = graph.invoke(
        invocation_state,
        {
            "configurable": {"thread_id": thread_id},
            "recursion_limit": options["max_total_graph_steps"],
        },
    )
    serialized = serialize_result(state)
    persist_run_artifacts(settings, run_id, serialized)
    return serialized
