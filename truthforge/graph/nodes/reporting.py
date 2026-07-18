"""Explanation, citation, and formatting graph nodes."""

from __future__ import annotations

from typing import Any

from truthforge.graph.dependencies import GraphDependencies
from truthforge.models.domain import Evidence, KeyConclusion
from truthforge.models.state import TruthForgeState


def _normalize_conclusions(
    conclusions: list[KeyConclusion],
    verdict,
    allowed_evidence_by_claim: dict[str, list[str]],
    evidence_pool: list[Evidence],
) -> list[KeyConclusion]:
    evidence_by_id = {item.id: item for item in evidence_pool}
    by_claim: dict[str, KeyConclusion] = {}
    for conclusion in conclusions:
        by_claim.setdefault(conclusion.claim_id, conclusion)
    normalized: list[KeyConclusion] = []
    for index, claim_result in enumerate(verdict.claim_results, start=1):
        allowed = set(allowed_evidence_by_claim.get(claim_result.claim_id, []))
        evidence_ids = [
            evidence_id for evidence_id in claim_result.evidence_ids if evidence_id in allowed
        ]
        evidence_id_set = set(evidence_ids)
        insufficient = claim_result.label == "缺乏证据" or not evidence_ids
        support_status = (
            "partially_supported"
            if claim_result.label == "缺乏证据" and evidence_ids
            else "insufficient_evidence"
            if insufficient
            else "supported"
        )
        model_conclusion = by_claim.get(claim_result.claim_id)
        excerpts = (
            [
                excerpt
                for excerpt in model_conclusion.evidence_excerpts
                if excerpt.evidence_id in evidence_id_set
                and excerpt.evidence_id in evidence_by_id
                and excerpt.text in evidence_by_id[excerpt.evidence_id].quote
            ]
            if model_conclusion is not None
            else []
        )
        normalized.append(
            KeyConclusion(
                conclusion_id=f"K{index:03d}",
                claim_id=claim_result.claim_id,
                text=claim_result.rationale,
                evidence_ids=evidence_ids,
                evidence_excerpts=excerpts,
                support_status=support_status,
            )
        )
    return normalized


def _short_report(verdict) -> str:
    return f"【结论】{verdict.label}。"


def make_explanation_node(deps: GraphDependencies):
    def explanation_node(state: TruthForgeState) -> dict[str, Any]:
        allowed = state.get("allowed_evidence_by_claim") or {
            claim.id: [
                evidence.id
                for evidence in state.get("evidence_pool", [])
                if evidence.claim_id == claim.id and evidence.status == "valid"
            ]
            for claim in state.get("claims", [])
        }
        try:
            output = deps.explanation_agent.write(
                state["final_verdict"],
                state.get("evidence_pool", []),
                allowed,
                fake_model=state["run_options"]["fake_model"],
                repair_notes=[issue.message for issue in state.get("citation_errors", [])],
            )
        except Exception as error:
            deps.logger.emit(
                "route",
                node="explanation",
                agent_id="explanation",
                route_reason="explanation agent failed; use deterministic conclusion fallback",
                status="error",
                message=type(error).__name__,
            )
            return {
                "key_conclusions": _normalize_conclusions(
                    [], state["final_verdict"], allowed, state.get("evidence_pool", [])
                ),
                "short_report": _short_report(state["final_verdict"]),
                "warnings": [*state.get("warnings", []), f"explanation:{type(error).__name__}"],
            }
        return {
            "key_conclusions": _normalize_conclusions(
                output.key_conclusions,
                state["final_verdict"],
                allowed,
                state.get("evidence_pool", []),
            ),
            "short_report": output.short_report,
        }

    return explanation_node


def make_citation_guard_node(deps: GraphDependencies):
    def citation_guard_node(state: TruthForgeState) -> dict[str, Any]:
        required_evidence_claim_ids = {
            claim_result.claim_id
            for claim_result in state["final_verdict"].claim_results
            if claim_result.label != "缺乏证据"
        }
        result = deps.citation_guard.validate(
            state.get("key_conclusions", []),
            state.get("evidence_pool", []),
            state.get("sources", {}),
            required_evidence_claim_ids=required_evidence_claim_ids,
            expected_claim_ids={item.claim_id for item in state["final_verdict"].claim_results},
        )
        deps.logger.emit(
            "route",
            node="citation_guard",
            route_reason="citation validation passed"
            if result.passed
            else "citation validation failed",
            input_refs=[item.conclusion_id for item in state.get("key_conclusions", [])],
            output_refs=[issue.code for issue in result.issues],
            status="ok" if result.passed else "error",
        )
        return {
            "citation_errors": result.issues,
            "citation_issue_history": [
                *state.get("citation_issue_history", []),
                *result.issues,
            ],
            "citation_downgraded_claim_ids": result.downgraded_claim_ids,
            "allowed_evidence_by_claim": result.allowed_evidence_by_claim,
            "citation_guard_passed": result.passed,
        }

    return citation_guard_node


def make_citation_repair_node():
    def citation_repair_node(state: TruthForgeState) -> dict[str, Any]:
        return {"citation_repair_count": state.get("citation_repair_count", 0) + 1}

    return citation_repair_node


def make_citation_downgrade_node(deps: GraphDependencies):
    def citation_downgrade_node(state: TruthForgeState) -> dict[str, Any]:
        verdict = state["final_verdict"].model_copy(deep=True)
        downgraded_claim_ids = set(state.get("citation_downgraded_claim_ids", []))
        allowed = state.get("allowed_evidence_by_claim", {})
        for claim_result in verdict.claim_results:
            claim_result.evidence_ids = [
                evidence_id
                for evidence_id in claim_result.evidence_ids
                if evidence_id in allowed.get(claim_result.claim_id, [])
            ]
            if claim_result.claim_id in downgraded_claim_ids:
                claim_result.label = "缺乏证据"
                claim_result.confidence = min(claim_result.confidence, 0.45)
                claim_result.rationale = "当前没有足够、可追溯的有效证据支持确定性判断。"
                claim_result.evidence_ids = []
                claim_result.missing_evidence = ["有效引用未通过校验"]
        verdict.unresolved_claim_ids = sorted(
            {item.claim_id for item in verdict.claim_results if item.label == "缺乏证据"}
        )
        verdict.label = "缺乏证据" if verdict.unresolved_claim_ids else verdict.label
        verdict.confidence = (
            min(verdict.confidence, 0.45) if verdict.unresolved_claim_ids else verdict.confidence
        )
        conclusions = _normalize_conclusions(
            state.get("key_conclusions", []),
            verdict,
            allowed,
            state.get("evidence_pool", []),
        )
        required_evidence_claim_ids = {
            item.claim_id for item in verdict.claim_results if item.label != "缺乏证据"
        }
        validation = deps.citation_guard.validate(
            conclusions,
            state.get("evidence_pool", []),
            state.get("sources", {}),
            required_evidence_claim_ids=required_evidence_claim_ids,
            expected_claim_ids={item.claim_id for item in verdict.claim_results},
        )
        return {
            "final_verdict": verdict,
            "key_conclusions": conclusions,
            "short_report": _short_report(verdict),
            "citation_errors": validation.issues,
            "citation_issue_history": [
                *state.get("citation_issue_history", []),
                *validation.issues,
            ],
            "citation_downgraded_claim_ids": validation.downgraded_claim_ids,
            "allowed_evidence_by_claim": validation.allowed_evidence_by_claim,
            "citation_guard_passed": validation.passed,
        }

    return citation_downgrade_node


def make_formatter_node(deps: GraphDependencies):
    def formatter_node(state: TruthForgeState) -> dict[str, Any]:
        report = deps.report_formatter.format(
            state["final_verdict"],
            state.get("key_conclusions", []),
            state.get("evidence_pool", []),
            state.get("sources", {}),
            state.get("timeline_conflicts", []),
            state.get("agent_reviews", []),
            state.get("retrieval_outcomes", {}),
            state.get("red_team_issues", []),
        )
        return {
            "full_report": report,
            "status": "completed",
            "unresolved_claim_ids": state["final_verdict"].unresolved_claim_ids,
        }

    return formatter_node
