"""Initialization and claim-decomposition graph nodes."""

from __future__ import annotations

from typing import Any

from truthforge.graph.dependencies import GraphDependencies
from truthforge.models.domain import Claim
from truthforge.models.state import TruthForgeState


def make_initialize_run():
    def initialize_run(state: TruthForgeState) -> dict[str, Any]:
        return {
            "revision_count": state.get("revision_count", 0),
            "search_steps": state.get("search_steps", {}),
            "web_calls": state.get("web_calls", {}),
            "memory_hits": state.get("memory_hits", []),
            "evidence_pool": state.get("evidence_pool", []),
            "key_conclusions": state.get("key_conclusions", []),
            "citation_errors": state.get("citation_errors", []),
            "allowed_evidence_by_claim": state.get("allowed_evidence_by_claim", {}),
            "citation_repair_count": state.get("citation_repair_count", 0),
            "citation_guard_passed": state.get("citation_guard_passed", False),
            "agent_reviews": state.get("agent_reviews", []),
            "evidence_finished_claim_ids": state.get("evidence_finished_claim_ids", []),
            "evidence_actions": state.get("evidence_actions", []),
            "forced_evidence_claim_ids": state.get("forced_evidence_claim_ids", []),
            "sources": state.get("sources", {}),
            "warnings": state.get("warnings", []),
            "tool_errors": state.get("tool_errors", []),
            "trace_refs": state.get("trace_refs", []),
            "status": "running",
        }

    return initialize_run


def make_claim_node(deps: GraphDependencies):
    def claim_node(state: TruthForgeState) -> dict[str, Any]:
        try:
            result = deps.claim_agent.run(
                state["user_query"], fake_model=state["run_options"]["fake_model"]
            )
        except Exception as error:
            deps.logger.emit(
                "route",
                node="claim",
                agent_id="claim",
                route_reason="claim agent failed; continue with evidence-limited fallback",
                status="error",
                message=type(error).__name__,
            )
            return {
                "claims": [
                    Claim(
                        id="C1",
                        text=state["user_query"],
                        claim_type="事实判断",
                        priority="high",
                        required_evidence=["可追溯证据"],
                    )
                ],
                "warnings": [*state.get("warnings", []), f"claim:{type(error).__name__}"],
            }
        return {"claims": result.claims}

    return claim_node


def make_baseline_claim_node():
    def baseline_claim_node(state: TruthForgeState) -> dict[str, Any]:
        return {
            "claims": [
                Claim(
                    id="C1",
                    text=state["user_query"],
                    claim_type="事实判断",
                    priority="high",
                    required_evidence=["固定预检索证据"],
                )
            ]
        }

    return baseline_claim_node
