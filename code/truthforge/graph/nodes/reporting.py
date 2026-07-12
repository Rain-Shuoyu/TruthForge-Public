"""Explanation, citation, and formatting graph nodes."""

from __future__ import annotations

from typing import Any

from truthforge.graph.dependencies import GraphDependencies
from truthforge.models.domain import KeyConclusion
from truthforge.models.state import TruthForgeState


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
            conclusions = [
                KeyConclusion(
                    conclusion_id=f"K{index:03d}",
                    claim_id=result.claim_id,
                    text=result.rationale,
                    support_status="insufficient_evidence"
                    if result.label == "缺乏证据"
                    else "supported",
                    evidence_ids=allowed.get(result.claim_id, [])
                    if result.label != "缺乏证据"
                    else [],
                )
                for index, result in enumerate(state["final_verdict"].claim_results, start=1)
            ]
            return {
                "key_conclusions": conclusions,
                "short_report": f"【结论】{state['final_verdict'].label}。",
                "warnings": [*state.get("warnings", []), f"explanation:{type(error).__name__}"],
            }
        return {
            "key_conclusions": output.key_conclusions,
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
            "allowed_evidence_by_claim": result.allowed_evidence_by_claim,
            "citation_guard_passed": result.passed,
        }

    return citation_guard_node


def make_citation_repair_node():
    def citation_repair_node(state: TruthForgeState) -> dict[str, Any]:
        return {"citation_repair_count": state.get("citation_repair_count", 0) + 1}

    return citation_repair_node


def make_citation_downgrade_node():
    def citation_downgrade_node(state: TruthForgeState) -> dict[str, Any]:
        verdict = state["final_verdict"].model_copy(deep=True)
        invalid_claims = {
            issue.claim_id for issue in state.get("citation_errors", []) if issue.claim_id
        }
        for claim_result in verdict.claim_results:
            if claim_result.claim_id in invalid_claims:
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
        conclusions = [
            conclusion.model_copy(
                update={
                    "text": "当前没有足够、可追溯的有效证据支持确定性判断。",
                    "evidence_ids": [],
                    "support_status": "insufficient_evidence",
                }
            )
            if conclusion.claim_id in invalid_claims
            else conclusion
            for conclusion in state.get("key_conclusions", [])
        ]
        return {
            "final_verdict": verdict,
            "key_conclusions": conclusions,
            "citation_guard_passed": True,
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
        )
        return {
            "full_report": report,
            "status": "completed",
            "unresolved_claim_ids": state["final_verdict"].unresolved_claim_ids,
        }

    return formatter_node
