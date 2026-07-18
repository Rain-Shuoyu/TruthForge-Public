"""Reflection and case-memory commit graph nodes."""

from __future__ import annotations

import re
from typing import Any

from truthforge.graph.dependencies import GraphDependencies
from truthforge.models.domain import RedTeamIssue
from truthforge.models.state import TruthForgeState
from truthforge.tools.vector import tokenize

_SEVERITY_ORDER = {"high": 0, "medium": 1, "low": 2}
_ROUTE_ORDER = {"evidence": 0, "verdict": 1, "none": 2}


def _issue_tokens(issue: RedTeamIssue) -> set[str]:
    return {token for token in tokenize(issue.description) if len(token) >= 2}


def _same_issue(left: RedTeamIssue, right: RedTeamIssue) -> bool:
    if left.category != right.category or left.claim_id != right.claim_id:
        return False
    left_text = re.sub(r"\s+", "", left.description).casefold()
    right_text = re.sub(r"\s+", "", right.description).casefold()
    if left_text == right_text:
        return True
    left_tokens = _issue_tokens(left)
    right_tokens = _issue_tokens(right)
    return bool(left_tokens and right_tokens) and (
        len(left_tokens & right_tokens) / min(len(left_tokens), len(right_tokens)) >= 0.75
    )


def _merge_issue(current: RedTeamIssue, candidate: RedTeamIssue) -> RedTeamIssue:
    route = min(
        (current.recommended_route, candidate.recommended_route), key=_ROUTE_ORDER.__getitem__
    )
    severity = min((current.severity, candidate.severity), key=_SEVERITY_ORDER.__getitem__)
    description = (
        candidate.description
        if len(candidate.description.strip()) < len(current.description.strip())
        else current.description
    )
    return current.model_copy(
        update={
            "recommended_route": route,
            "severity": severity,
            "description": description,
        }
    )


def _canonicalize_issues(issues: list[RedTeamIssue]) -> list[RedTeamIssue]:
    canonical: list[RedTeamIssue] = []
    seen_ids: set[str] = set()
    for index, issue in enumerate(issues, start=1):
        duplicate_index = next(
            (item_index for item_index, current in enumerate(canonical) if _same_issue(current, issue)),
            None,
        )
        if duplicate_index is not None:
            canonical[duplicate_index] = _merge_issue(canonical[duplicate_index], issue)
            continue
        issue_id = issue.id if issue.id not in seen_ids else f"{issue.id}_{index}"
        seen_ids.add(issue_id)
        canonical.append(issue.model_copy(update={"id": issue_id}))
    return sorted(
        canonical,
        key=lambda item: (
            _SEVERITY_ORDER[item.severity],
            _ROUTE_ORDER[item.recommended_route],
            item.claim_id or "",
        ),
    )[:3]


def _forced_evidence_resolution(
    state: TruthForgeState, issue: RedTeamIssue
) -> tuple[str, str]:
    verdict_result = next(
        (
            result
            for result in state["final_verdict"].claim_results
            if result.claim_id == issue.claim_id
        ),
        None,
    )
    cited_evidence_ids = set(verdict_result.evidence_ids) if verdict_result else set()
    outcome = state.get("retrieval_outcomes", {}).get(issue.claim_id or "", {})
    attempts = outcome.get("attempts", []) if isinstance(outcome, dict) else []
    forced_attempts = [
        attempt for attempt in attempts if isinstance(attempt, dict) and attempt.get("forced")
    ]
    targeted_issue = next(
        (
            candidate
            for candidate in state.get("red_team_issues", [])
            if candidate.claim_id == issue.claim_id
            and candidate.recommended_route == "evidence"
            and candidate.resolution == "pending"
        ),
        None,
    )
    forced_cited_evidence_ids = {
        evidence_id
        for attempt in forced_attempts
        for evidence_id in set(attempt.get("usable_evidence_ids", [])) & cited_evidence_ids
    }
    if targeted_issue is not None and issue.id == targeted_issue.id and forced_cited_evidence_ids:
        return "addressed", "强制补证新增的可引用证据已被最终裁决引用，并覆盖本次补证目标。"
    if forced_cited_evidence_ids:
        return "unresolved", "强制补证已被最终引用，但本次只覆盖另一条证据问题；已达到一次修订上限。"
    if forced_attempts:
        return "unresolved", "已执行一次强制补证，但未产生被最终裁决引用的可用新证据；该证据缺口仍未解决。"
    forced_outcome = state.get("forced_evidence_outcomes", {}).get(issue.claim_id or "")
    detail = f"（{forced_outcome}）" if forced_outcome else ""
    return "blocked", f"强制补证未能执行{detail}；已达到一次修订上限。"


def make_red_team_node(deps: GraphDependencies):
    def red_team_node(state: TruthForgeState) -> dict[str, Any]:
        history = _canonicalize_issues(list(state.get("red_team_issues", [])))
        try:
            challenged = _canonicalize_issues(
                deps.red_team_agent.challenge(
                    state["claims"],
                    state["final_verdict"],
                    fake_model=state["run_options"]["fake_model"],
                )
            )
        except Exception as error:
            deps.logger.emit(
                "route",
                node="red_team",
                agent_id="red_team",
                route_reason="red-team review failed; continue with the cautious verdict",
                status="error",
                message=type(error).__name__,
            )
            return {"warnings": [*state.get("warnings", []), f"red_team:{type(error).__name__}"]}
        if not history:
            issues = [
                issue.model_copy(
                    update={
                        "resolution": "pending" if issue.recommended_route != "none" else "addressed",
                        "resolution_reason": (
                            None
                            if issue.recommended_route != "none"
                            else "该反馈已作为报告限制保留，无需额外回路。"
                        ),
                    }
                )
                for issue in challenged
            ]
            return {"red_team_issues": issues}
        updated: list[RedTeamIssue] = []
        for issue in history:
            if issue.recommended_route == "evidence":
                resolution, reason = _forced_evidence_resolution(state, issue)
                updated.append(
                    issue.model_copy(
                        update={"resolution": resolution, "resolution_reason": reason}
                    )
                )
                continue
            updated.append(
                issue.model_copy(
                    update={
                        "resolution": "addressed",
                        "resolution_reason": "反馈已进入一次有界反思，最终结论已保留相应限制。",
                    }
                )
            )
        return {"red_team_issues": _canonicalize_issues(updated)}

    return red_team_node


def make_revision_increment_node():
    def revision_increment(state: TruthForgeState) -> dict[str, Any]:
        requested_claim_ids = [
            issue.claim_id
            for issue in state.get("red_team_issues", [])
            if issue.resolution == "pending"
            and issue.recommended_route == "evidence"
            and issue.claim_id
        ]
        return {
            "revision_count": state.get("revision_count", 0) + 1,
            "forced_evidence_claim_ids": requested_claim_ids[:1],
        }

    return revision_increment


def make_memory_commit_node(deps: GraphDependencies):
    def memory_commit_node(state: TruthForgeState) -> dict[str, Any]:
        if not state["run_options"].get("memory_commit_enabled", True):
            deps.logger.emit(
                "route",
                node="memory_commit",
                route_reason="case memory commit disabled by run profile",
            )
            return {}
        if (
            not state.get("citation_guard_passed")
            or state["final_verdict"].unresolved_claim_ids
            or any(
                issue.recommended_route == "evidence" and issue.resolution != "addressed"
                for issue in state.get("red_team_issues", [])
            )
            or not any(
                conclusion.support_status == "supported"
                for conclusion in state.get("key_conclusions", [])
            )
        ):
            deps.logger.emit(
                "route",
                node="memory_commit",
                route_reason="only resolved citation-safe conclusions may enter case memory",
            )
            return {}
        verdict = state["final_verdict"]
        case = {
            "title": state["user_query"],
            "category": "runtime_verification",
            "rumor_pattern": "; ".join(
                item.contradiction_type for item in state.get("contradictions", [])
            )
            or "unclassified",
            "truth": verdict.reasoning_summary,
            "key_evidence": [
                evidence_id
                for conclusion in state.get("key_conclusions", [])
                for evidence_id in conclusion.evidence_ids
            ],
            "verification_strategy": [
                "检索当前可追溯证据",
                "区分适用条件",
                "保留证据不足项",
            ],
            "quality_status": "provisional",
        }
        try:
            memory_id = deps.memory_tool.upsert_case(case)
        except Exception as error:
            deps.logger.emit(
                "tool_result",
                node="memory_commit",
                tool_name="case_memory_upsert",
                input_refs=[item.id for item in state.get("evidence_pool", [])],
                status="error",
                message=type(error).__name__,
            )
            return {"warnings": [*state.get("warnings", []), f"memory_commit:{type(error).__name__}"]}
        deps.logger.emit(
            "tool_result",
            node="memory_commit",
            tool_name="case_memory_upsert",
            input_refs=[item.id for item in state.get("evidence_pool", [])],
            output_refs=[memory_id],
            memory_ids=[memory_id],
        )
        return {"trace_refs": [*state.get("trace_refs", []), memory_id]}

    return memory_commit_node
