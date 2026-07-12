"""Reflection and case-memory commit graph nodes."""

from __future__ import annotations

from typing import Any

from truthforge.graph.dependencies import GraphDependencies
from truthforge.models.state import TruthForgeState


def make_red_team_node(deps: GraphDependencies):
    def red_team_node(state: TruthForgeState) -> dict[str, Any]:
        try:
            issues = deps.red_team_agent.challenge(
                state["claims"], state["final_verdict"], fake_model=state["run_options"]["fake_model"]
            )
        except Exception as error:
            deps.logger.emit(
                "route",
                node="red_team",
                agent_id="red_team",
                route_reason="red team failed; continue to evidence-safe report",
                status="error",
                message=type(error).__name__,
            )
            return {
                "red_team_issues": [],
                "warnings": [*state.get("warnings", []), f"red_team:{type(error).__name__}"],
            }
        return {"red_team_issues": issues}

    return red_team_node


def make_revision_increment_node():
    def revision_increment(state: TruthForgeState) -> dict[str, Any]:
        forced_claim_ids = [
            issue.claim_id
            for issue in state.get("red_team_issues", [])
            if issue.recommended_route == "evidence" and issue.claim_id
        ]
        return {
            "revision_count": state.get("revision_count", 0) + 1,
            "forced_evidence_claim_ids": forced_claim_ids,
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
        verdict = state["final_verdict"]
        case = {
            "title": state["user_query"],
            "category": "runtime_verification",
            "rumor_pattern": "; ".join(
                item.contradiction_type for item in state.get("contradictions", [])
            )
            or "unclassified",
            "truth": verdict.reasoning_summary,
            "key_evidence": [item.id for item in state.get("evidence_pool", [])],
            "verification_strategy": [
                "检索当前可追溯证据",
                "区分适用条件",
                "保留证据不足项",
            ],
            "quality_status": "provisional",
        }
        memory_id = deps.memory_tool.upsert_case(case)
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
