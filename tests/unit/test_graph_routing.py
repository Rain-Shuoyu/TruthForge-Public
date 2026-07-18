from truthforge.graph.routing import (
    route_after_citation_guard,
    route_after_claim,
    route_after_evidence,
    route_after_initialize,
    route_after_red_team,
    route_after_verdict,
)
from truthforge.models.domain import Claim, RedTeamIssue


def _state(**updates):
    return {
        "claims": [Claim(id="C1", text="待核查主张", claim_type="事实判断")],
        "evidence_finished_claim_ids": [],
        "revision_count": 0,
        "red_team_issues": [],
        "citation_guard_passed": False,
        "citation_repair_count": 0,
        "run_options": {
            "run_mode": "multi_agent",
            "enable_reflection": True,
            "max_revision_count": 2,
        },
        **updates,
    }


def test_initial_and_claim_routes_select_baseline_only_for_single_agent():
    baseline = _state(run_options={**_state()["run_options"], "run_mode": "single_agent"})

    assert route_after_initialize(baseline) == "baseline_claim"
    assert route_after_claim(baseline) == "baseline"
    assert route_after_initialize(_state()) == "claim"
    assert route_after_claim(_state()) == "memory"


def test_evidence_route_waits_until_every_claim_is_finished():
    state = _state(
        claims=[
            Claim(id="C1", text="第一条主张", claim_type="事实判断"),
            Claim(id="C2", text="第二条主张", claim_type="事实判断"),
        ],
        evidence_finished_claim_ids=["C1"],
    )

    assert route_after_evidence(state) == "evidence"
    state["evidence_finished_claim_ids"].append("C2")
    assert route_after_evidence(state) == "credibility"


def test_evidence_route_consumes_forced_claims_after_initial_pass():
    state = _state(
        claims=[
            Claim(id="C1", text="第一条主张", claim_type="事实判断"),
            Claim(id="C2", text="第二条主张", claim_type="事实判断"),
        ],
        evidence_finished_claim_ids=["C1", "C2"],
        forced_evidence_claim_ids=["C2", "unknown"],
    )

    assert route_after_evidence(state) == "evidence"
    state["forced_evidence_claim_ids"] = []
    assert route_after_evidence(state) == "credibility"


def test_verdict_route_respects_reflection_profile():
    assert route_after_verdict(_state()) == "red_team"
    assert route_after_verdict(_state(run_options={**_state()["run_options"], "enable_reflection": False})) == "explanation"


def test_red_team_route_prioritizes_evidence_then_verdict_and_stops_at_cap():
    evidence_issue = RedTeamIssue(
        id="RT1",
        category="missing_evidence",
        description="缺少关键证据",
        severity="high",
        claim_id="C1",
        recommended_route="evidence",
    )
    verdict_issue = evidence_issue.model_copy(
        update={"id": "RT2", "category": "wording", "recommended_route": "verdict"}
    )

    assert route_after_red_team(_state(red_team_issues=[verdict_issue, evidence_issue])) == "evidence"
    assert route_after_red_team(_state(red_team_issues=[verdict_issue])) == "verdict"
    assert route_after_red_team(
        _state(red_team_issues=[evidence_issue.model_copy(update={"recommended_route": "none"})])
    ) == "explanation"
    assert route_after_red_team(_state(red_team_issues=[evidence_issue], revision_count=2)) == "explanation"


def test_citation_route_repairs_once_then_downgrades():
    assert route_after_citation_guard(_state(citation_guard_passed=True)) == "formatter"
    assert route_after_citation_guard(_state()) == "citation_repair"
    assert route_after_citation_guard(_state(citation_repair_count=1)) == "citation_downgrade"
