from main import run


def test_verdict_model_failure_returns_cited_safe_insufficient_evidence_report(monkeypatch):
    from truthforge.agents.verdict import VerdictAgent

    def fail(*_args, **_kwargs):
        raise RuntimeError("persistent_model_failure")

    monkeypatch.setattr(VerdictAgent, "decide", fail)
    result = run(
        "手机整夜充电一定会爆炸吗？",
        case_key="battery_overnight",
        search_mode="cache",
        fake_model=True,
        evaluation_mode=True,
    )

    assert result["status"] == "completed"
    assert result["final_verdict"]["label"] == "缺乏证据"
    assert result["citation_guard_passed"] is True
    assert result["unresolved_claim_ids"]
    assert any(warning == "verdict:RuntimeError" for warning in result["warnings"])
    assert "模型裁决不可用" in result["full_report"]


def _run_battery_case(*, profile="full"):
    return run(
        "手机整夜充电一定会爆炸吗？",
        case_key="battery_overnight",
        search_mode="cache",
        fake_model=True,
        profile=profile,
        evaluation_mode=True,
    )


def _assert_safe_completed_result(result, warning):
    assert result["status"] == "completed"
    assert result["citation_guard_passed"] is True
    assert warning in result["warnings"]
    assert all(
        evidence_id in {evidence["id"] for evidence in result["evidence_pool"]}
        for conclusion in result["key_conclusions"]
        for evidence_id in conclusion["evidence_ids"]
    )


def test_evidence_planner_failure_stops_retrieval_without_looping(monkeypatch):
    from truthforge.agents.evidence import EvidenceAgent

    def fail(*_args, **_kwargs):
        raise RuntimeError("persistent_model_failure")

    monkeypatch.setattr(EvidenceAgent, "plan", fail)
    result = _run_battery_case()

    _assert_safe_completed_result(result, "evidence:RuntimeError")
    assert result["evidence_pool"] == []
    assert result["final_verdict"]["label"] == "缺乏证据"


def test_claim_model_failure_uses_single_evidence_limited_claim(monkeypatch):
    from truthforge.agents.claim import ClaimAgent

    def fail(*_args, **_kwargs):
        raise RuntimeError("persistent_model_failure")

    monkeypatch.setattr(ClaimAgent, "run", fail)
    result = _run_battery_case()

    _assert_safe_completed_result(result, "claim:RuntimeError")
    assert result["claims"][0]["id"] == "C1"
    assert result["claims"][0]["text"] == "手机整夜充电一定会爆炸吗？"
    assert result["claims"][0]["required_evidence"] == ["可追溯证据"]


def test_credibility_model_failure_retains_deterministic_assessments(monkeypatch):
    from truthforge.agents.credibility import CredibilityAgent

    def fail(*_args, **_kwargs):
        raise RuntimeError("persistent_model_failure")

    monkeypatch.setattr(CredibilityAgent, "review", fail)
    result = _run_battery_case()

    _assert_safe_completed_result(result, "credibility:RuntimeError")
    assert result["credibility_assessments"]


def test_timeline_model_failure_retains_deterministic_timeline(monkeypatch):
    from truthforge.agents.timeline import TimelineAgent

    def fail(*_args, **_kwargs):
        raise RuntimeError("persistent_model_failure")

    monkeypatch.setattr(TimelineAgent, "review", fail)
    result = _run_battery_case()

    _assert_safe_completed_result(result, "timeline:RuntimeError")
    assert result["timeline_events"]


def test_contradiction_model_failure_completes_without_model_output(monkeypatch):
    from truthforge.agents.contradiction import ContradictionAgent

    def fail(*_args, **_kwargs):
        raise RuntimeError("persistent_model_failure")

    monkeypatch.setattr(ContradictionAgent, "analyze", fail)
    result = _run_battery_case()

    _assert_safe_completed_result(result, "contradiction:RuntimeError")
    assert result["contradictions"] == []


def test_red_team_model_failure_bypasses_reflection_safely(monkeypatch):
    from truthforge.agents.red_team import RedTeamAgent

    def fail(*_args, **_kwargs):
        raise RuntimeError("persistent_model_failure")

    monkeypatch.setattr(RedTeamAgent, "challenge", fail)
    result = _run_battery_case()

    _assert_safe_completed_result(result, "red_team:RuntimeError")
    assert result["red_team_issues"] == []


def test_explanation_model_failure_uses_registered_evidence_only(monkeypatch):
    from truthforge.agents.explanation import ExplanationAgent

    def fail(*_args, **_kwargs):
        raise RuntimeError("persistent_model_failure")

    monkeypatch.setattr(ExplanationAgent, "write", fail)
    result = _run_battery_case()

    _assert_safe_completed_result(result, "explanation:RuntimeError")
    assert result["key_conclusions"]


def test_baseline_model_failure_returns_safe_insufficient_evidence_report(monkeypatch):
    from truthforge.agents.baseline import BaselineAgent

    def fail(*_args, **_kwargs):
        raise RuntimeError("persistent_model_failure")

    monkeypatch.setattr(BaselineAgent, "decide", fail)
    result = _run_battery_case(profile="single_agent")

    _assert_safe_completed_result(result, "baseline:RuntimeError")
    assert result["final_verdict"]["label"] == "缺乏证据"
