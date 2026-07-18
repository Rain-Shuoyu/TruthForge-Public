import json

from main import run
from truthforge.agents.claim import ClaimAgent
from truthforge.models.domain import Claim, ClaimSet
from truthforge.services.config import load_settings


def _events(run_id: str) -> list[dict]:
    path = load_settings().code_root / "outputs" / "logs" / f"{run_id}.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def _model_agents(events: list[dict]) -> list[str]:
    return [
        event["agent_id"]
        for event in events
        if event["event_type"] == "model_call" and event["status"] == "started"
    ]


def test_full_profile_runs_required_agents_without_atomic_admission_agents():
    result = run(
        "手机整夜充电一定会爆炸吗？",
        case_key="battery_overnight",
        search_mode="cache",
        fake_model=True,
        profile="full",
        evaluation_mode=True,
    )
    agents = _model_agents(_events(result["run_id"]))

    assert {
        "claim",
        "evidence",
        "credibility",
        "timeline",
        "contradiction",
        "verdict",
        "red_team",
        "explanation",
    } <= set(agents)
    assert "evidence_admission" not in agents
    assert "requirement_support" not in agents
    assert result["revision_count"] <= 1
    assert len(result["red_team_issues"]) <= 3
    assert result["citation_guard_passed"] is True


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


def test_single_agent_profile_uses_baseline_without_extra_admission_agents():
    result = run(
        "手机整夜充电一定会爆炸吗？",
        case_key="battery_overnight",
        search_mode="cache",
        fake_model=True,
        profile="single_agent",
        evaluation_mode=True,
    )
    model_agents = _model_agents(_events(result["run_id"]))

    assert "baseline" in model_agents
    assert set(model_agents) <= {"baseline"}
    assert model_agents.count("baseline") == 1
    assert result["memory_hits"] == []
    assert result["citation_guard_passed"] is True


def test_claim_agent_limits_complex_output_to_three_claims_and_five_hints(monkeypatch):
    claims = [
        Claim(
            id=f"raw-{index}",
            text=f"主张 {index}",
            claim_type="事实判断",
            requirements=[
                {"text": f"证据方向 {item}", "kind": "required_evidence"}
                for item in range(4)
            ]
            + [
                {"text": f"条件 {item}", "kind": "condition"}
                for item in range(4)
            ],
        )
        for index in range(5)
    ]

    def call(self, schema, _payload, *, input_refs):
        return schema.model_validate(ClaimSet(claims=claims).model_dump())

    monkeypatch.setattr(ClaimAgent, "_call", call)
    agent = ClaimAgent.__new__(ClaimAgent)

    result = agent.run("复杂传闻", fake_model=False)

    assert [claim.id for claim in result.claims] == ["C1", "C2", "C3"]
    assert all(len(claim.required_evidence) <= 2 for claim in result.claims)
    assert all(len(claim.conditions) <= 3 for claim in result.claims)
