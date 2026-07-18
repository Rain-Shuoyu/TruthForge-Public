from types import SimpleNamespace

from truthforge.graph.nodes.reflection import make_memory_commit_node, make_red_team_node
from truthforge.graph.routing import route_after_red_team
from truthforge.models.domain import Claim, ClaimVerdict, KeyConclusion, RedTeamIssue, Verdict


class _RedTeamAgent:
    def __init__(self, issues):
        self.issues = issues

    def challenge(self, *_args, **_kwargs):
        return self.issues


class _Logger:
    def emit(self, *_args, **_kwargs):
        return None


def _state(*, issues, verdict, revision_count=0, retrieval_outcomes=None, forced_evidence_outcomes=None):
    return {
        "claims": [Claim(id="C1", text="待核查主张", claim_type="事实判断")],
        "final_verdict": verdict,
        "red_team_issues": issues,
        "revision_count": revision_count,
        "retrieval_outcomes": retrieval_outcomes or {},
        "forced_evidence_outcomes": forced_evidence_outcomes or {},
        "evidence_pool": [],
        "run_options": {"fake_model": True, "max_revision_count": 2},
        "warnings": [],
    }


def _verdict(*, unresolved=False, confidence=0.8, evidence_ids=None):
    return Verdict(
        label="缺乏证据" if unresolved else "基本不实",
        confidence=confidence,
        reasoning_summary="测试",
        claim_results=[
            ClaimVerdict(
                claim_id="C1",
                label="缺乏证据" if unresolved else "基本不实",
                confidence=confidence,
                rationale="测试",
                missing_evidence=["关键证据"] if unresolved else [],
                evidence_ids=evidence_ids or [],
            )
        ],
        unresolved_claim_ids=["C1"] if unresolved else [],
    )


def _issue(*, route="evidence", description="需要补充直接证据。"):
    return RedTeamIssue(
        id="RT1",
        category="missing_evidence",
        description=description,
        severity="high",
        claim_id="C1",
        recommended_route=route,
    )


def test_first_red_team_pass_keeps_only_pending_actionable_feedback():
    deps = SimpleNamespace(red_team_agent=_RedTeamAgent([_issue()]), logger=_Logger())

    update = make_red_team_node(deps)(_state(issues=[], verdict=_verdict()))

    assert len(update["red_team_issues"]) == 1
    assert update["red_team_issues"][0].resolution == "pending"
    assert route_after_red_team({**_state(issues=[], verdict=_verdict()), **update}) == "evidence"


def test_duplicate_feedback_with_different_routes_merges_to_one_evidence_route():
    duplicate = _issue(route="verdict", description="需要补充直接、可追溯的证据。")
    deps = SimpleNamespace(red_team_agent=_RedTeamAgent([_issue(), duplicate]), logger=_Logger())

    update = make_red_team_node(deps)(_state(issues=[], verdict=_verdict()))

    assert len(update["red_team_issues"]) == 1
    assert update["red_team_issues"][0].recommended_route == "evidence"


def test_feedback_is_capped_at_three_items():
    issues = [
        _issue(description="补充直接证据。"),
        _issue(route="verdict", description="需要收紧结论表述。"),
        _issue(route="none", description="报告应说明适用范围。"),
        RedTeamIssue(
            id="RT2",
            category="conflict",
            description="需要解释来源之间的冲突。",
            severity="medium",
            claim_id="C1",
            recommended_route="verdict",
        ),
    ]
    deps = SimpleNamespace(red_team_agent=_RedTeamAgent(issues), logger=_Logger())

    update = make_red_team_node(deps)(_state(issues=[], verdict=_verdict()))

    assert len(update["red_team_issues"]) == 3


def test_second_red_team_pass_marks_uncited_forced_evidence_unresolved_without_new_loop():
    issue = _issue()
    deps = SimpleNamespace(red_team_agent=_RedTeamAgent([]), logger=_Logger())
    state = _state(
        issues=[issue],
        verdict=_verdict(),
        revision_count=1,
        retrieval_outcomes={
            "C1": {
                "attempts": [
                    {"forced": True, "usable_evidence_ids": ["E2"], "error_code": None}
                ]
            }
        },
    )

    update = make_red_team_node(deps)(state)

    result = update["red_team_issues"][0]
    assert result.resolution == "unresolved"
    assert "未产生被最终裁决引用" in result.resolution_reason
    assert route_after_red_team({**state, **update}) == "explanation"


def test_second_red_team_pass_marks_cited_forced_evidence_addressed():
    issue = _issue()
    deps = SimpleNamespace(red_team_agent=_RedTeamAgent([]), logger=_Logger())
    state = _state(
        issues=[issue],
        verdict=_verdict(evidence_ids=["E2"]),
        revision_count=1,
        retrieval_outcomes={
            "C1": {
                "attempts": [
                    {"forced": True, "usable_evidence_ids": ["E2"], "error_code": None}
                ]
            }
        },
    )

    update = make_red_team_node(deps)(state)

    assert update["red_team_issues"][0].resolution == "addressed"


def test_second_red_team_pass_leaves_non_targeted_evidence_issue_unresolved():
    targeted = _issue(description="补充肉松和棉花的成分对比。")
    other = RedTeamIssue(
        id="RT2",
        category="condition",
        description="确认是否存在独立的真实案例。",
        severity="medium",
        claim_id="C1",
        recommended_route="evidence",
    )
    deps = SimpleNamespace(red_team_agent=_RedTeamAgent([]), logger=_Logger())
    state = _state(
        issues=[targeted, other],
        verdict=_verdict(evidence_ids=["E2"]),
        revision_count=1,
        retrieval_outcomes={
            "C1": {
                "attempts": [
                    {"forced": True, "usable_evidence_ids": ["E2"], "error_code": None}
                ]
            }
        },
    )

    update = make_red_team_node(deps)(state)
    by_id = {issue.id: issue for issue in update["red_team_issues"]}

    assert by_id["RT1"].resolution == "addressed"
    assert by_id["RT2"].resolution == "unresolved"
    assert "另一条证据问题" in by_id["RT2"].resolution_reason


class _MemoryTool:
    def upsert_case(self, _case):
        raise AssertionError("unresolved verdict must not enter case memory")


class _SuccessfulMemoryTool:
    def upsert_case(self, _case):
        return "M1"


class _FailingMemoryTool:
    def upsert_case(self, _case):
        raise RuntimeError("storage unavailable")


def _memory_state(*, verdict, issues):
    return {
        **_state(issues=issues, verdict=verdict),
        "run_options": {"memory_commit_enabled": True},
        "citation_guard_passed": True,
        "key_conclusions": [
            KeyConclusion(
                conclusion_id="K1",
                claim_id="C1",
                text="可追溯结论。",
                support_status="supported",
                evidence_ids=["E1"],
            )
        ],
        "evidence_pool": [],
        "trace_refs": [],
        "user_query": "待核查主张",
        "contradictions": [],
    }


def test_unresolved_verdict_never_commits_case_memory():
    deps = SimpleNamespace(logger=_Logger(), memory_tool=_MemoryTool())

    assert make_memory_commit_node(deps)(_memory_state(verdict=_verdict(unresolved=True), issues=[])) == {}


def test_pending_high_severity_feedback_blocks_memory_commit():
    deps = SimpleNamespace(logger=_Logger(), memory_tool=_MemoryTool())

    assert make_memory_commit_node(deps)(_memory_state(verdict=_verdict(), issues=[_issue()])) == {}


def test_unresolved_evidence_feedback_blocks_memory_commit_regardless_of_severity():
    deps = SimpleNamespace(logger=_Logger(), memory_tool=_MemoryTool())
    issue = _issue().model_copy(update={"severity": "medium", "resolution": "unresolved"})

    assert make_memory_commit_node(deps)(_memory_state(verdict=_verdict(), issues=[issue])) == {}


def test_memory_write_failure_preserves_completed_run():
    deps = SimpleNamespace(logger=_Logger(), memory_tool=_FailingMemoryTool())

    assert make_memory_commit_node(deps)(_memory_state(verdict=_verdict(), issues=[])) == {
        "warnings": ["memory_commit:RuntimeError"]
    }


def test_memory_write_records_trace_reference_on_success():
    deps = SimpleNamespace(logger=_Logger(), memory_tool=_SuccessfulMemoryTool())

    assert make_memory_commit_node(deps)(_memory_state(verdict=_verdict(), issues=[])) == {
        "trace_refs": ["M1"]
    }
