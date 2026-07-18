"""Evidence assessment and verdict graph nodes."""

from __future__ import annotations

from typing import Any

from truthforge.graph.dependencies import GraphDependencies
from truthforge.graph.nodes.fallbacks import fallback_verdict
from truthforge.models.domain import AgentReview, Source
from truthforge.models.state import TruthForgeState


def _upsert_review(reviews: list[AgentReview], review: AgentReview) -> list[AgentReview]:
    return [item for item in reviews if item.agent_id != review.agent_id] + [review]


def make_credibility_node(deps: GraphDependencies):
    def credibility_node(state: TruthForgeState) -> dict[str, Any]:
        sources: dict[str, Source] = state.get("sources", {})
        assessments = [
            deps.credibility_tool.assess(evidence.id, sources[evidence.source_id])
            for evidence in state.get("evidence_pool", [])
            if evidence.source_id in sources
        ]
        try:
            review = deps.credibility_agent.review(
                assessments, fake_model=state["run_options"]["fake_model"]
            )
        except Exception as error:
            deps.logger.emit(
                "route",
                node="credibility",
                agent_id="credibility",
                route_reason="credibility review failed; retain deterministic scores",
                status="error",
                message=type(error).__name__,
            )
            return {
                "credibility_assessments": assessments,
                "warnings": [*state.get("warnings", []), f"credibility:{type(error).__name__}"],
            }
        review.affected_claim_ids = sorted(
            {item.claim_id for item in state.get("evidence_pool", [])}
        )
        return {
            "credibility_assessments": assessments,
            "agent_reviews": _upsert_review(state.get("agent_reviews", []), review),
        }

    return credibility_node


def make_timeline_node(deps: GraphDependencies):
    def timeline_node(state: TruthForgeState) -> dict[str, Any]:
        events = deps.timeline_tool.extract_events(
            state.get("evidence_pool", []), sources=state.get("sources", {})
        )
        claim_texts = {claim.id: claim.text for claim in state.get("claims", [])}
        conflicts = deps.timeline_tool.detect_conflicts(events, claim_texts=claim_texts)
        try:
            review = deps.timeline_agent.review(
                events, conflicts, fake_model=state["run_options"]["fake_model"]
            )
        except Exception as error:
            deps.logger.emit(
                "route",
                node="timeline",
                agent_id="timeline",
                route_reason="timeline review failed; retain deterministic conflicts",
                status="error",
                message=type(error).__name__,
            )
            return {
                "timeline_events": events,
                "timeline_conflicts": conflicts,
                "warnings": [*state.get("warnings", []), f"timeline:{type(error).__name__}"],
            }
        return {
            "timeline_events": events,
            "timeline_conflicts": conflicts,
            "agent_reviews": _upsert_review(state.get("agent_reviews", []), review),
        }

    return timeline_node


def make_contradiction_node(deps: GraphDependencies):
    def contradiction_node(state: TruthForgeState) -> dict[str, Any]:
        try:
            results, review = deps.contradiction_agent.analyze(
                state["claims"],
                state.get("evidence_pool", []),
                fake_model=state["run_options"]["fake_model"],
            )
        except Exception as error:
            deps.logger.emit(
                "route",
                node="contradiction",
                agent_id="contradiction",
                route_reason="contradiction review failed; continue without model contradictions",
                status="error",
                message=type(error).__name__,
            )
            return {
                "contradictions": [],
                "warnings": [*state.get("warnings", []), f"contradiction:{type(error).__name__}"],
            }
        return {
            "contradictions": results,
            "agent_reviews": _upsert_review(state.get("agent_reviews", []), review),
        }

    return contradiction_node


def make_verdict_node(deps: GraphDependencies):
    def verdict_node(state: TruthForgeState) -> dict[str, Any]:
        try:
            verdict = deps.verdict_agent.decide(
                state["claims"],
                state.get("evidence_pool", []),
                state.get("credibility_assessments", []),
                state.get("contradictions", []),
                state.get("timeline_conflicts", []),
                state.get("agent_reviews", []),
                state.get("red_team_issues", []),
                state.get("sources", {}),
                state.get("forced_evidence_outcomes", {}),
                citation_guard=deps.citation_guard,
                fake_model=state["run_options"]["fake_model"],
                is_revision="initial_verdict" in state,
            )
        except Exception as error:
            deps.logger.emit(
                "route",
                node="verdict",
                agent_id="verdict",
                route_reason="verdict agent failed; downgrade to insufficient evidence",
                status="error",
                message=type(error).__name__,
            )
            verdict = fallback_verdict(state["claims"])
            return {
                "initial_verdict": state.get("initial_verdict", verdict),
                "final_verdict": verdict,
                "warnings": [*state.get("warnings", []), f"verdict:{type(error).__name__}"],
            }
        return {"initial_verdict": state.get("initial_verdict", verdict), "final_verdict": verdict}

    return verdict_node
