import json

from main import run
from truthforge.services.config import load_settings


def _events(run_id: str) -> list[dict]:
    path = load_settings().code_root / "outputs" / "logs" / f"{run_id}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_no_reflection_profile_skips_red_team_model_call():
    result = run(
        "手机整夜充电一定会爆炸吗？",
        case_key="battery_overnight",
        search_mode="cache",
        fake_model=True,
        profile="no_reflection",
        evaluation_mode=True,
    )
    events = _events(result["run_id"])

    assert result["revision_count"] == 0
    assert not any(event.get("agent_id") == "red_team" for event in events)
    assert not result["trace_refs"]


def test_no_memory_profile_skips_memory_recall_and_commit():
    result = run(
        "手机整夜充电一定会爆炸吗？",
        case_key="battery_overnight",
        search_mode="cache",
        fake_model=True,
        profile="no_memory",
        evaluation_mode=True,
    )
    events = _events(result["run_id"])

    assert result["memory_hits"] == []
    assert not result["trace_refs"]
    assert any(
        event.get("route_reason") == "case memory disabled by run profile" for event in events
    )


def test_single_agent_profile_uses_only_baseline_model_call():
    result = run(
        "手机整夜充电一定会爆炸吗？",
        case_key="battery_overnight",
        search_mode="cache",
        fake_model=True,
        profile="single_agent",
        evaluation_mode=True,
    )
    events = _events(result["run_id"])
    model_agents = [
        event["agent_id"]
        for event in events
        if event["event_type"] == "model_call" and event["status"] == "started"
    ]

    assert model_agents == ["baseline"]
    assert result["memory_hits"] == []
    assert result["citation_guard_passed"] is True
