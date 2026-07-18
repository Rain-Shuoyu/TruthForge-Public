"""LangGraph assembly for the TruthForge verification workflow."""

from __future__ import annotations

from typing import Any

from langgraph.graph import END, START, StateGraph

from truthforge.graph.dependencies import GraphDependencies
from truthforge.graph.nodes import (
    make_baseline_claim_node,
    make_baseline_node,
    make_citation_downgrade_node,
    make_citation_guard_node,
    make_citation_repair_node,
    make_claim_node,
    make_contradiction_node,
    make_credibility_node,
    make_evidence_node,
    make_explanation_node,
    make_formatter_node,
    make_initialize_run,
    make_memory_commit_node,
    make_memory_node,
    make_red_team_node,
    make_revision_increment_node,
    make_timeline_node,
    make_verdict_node,
)
from truthforge.graph.routing import (
    route_after_citation_guard,
    route_after_claim,
    route_after_evidence,
    route_after_initialize,
    route_after_red_team,
    route_after_verdict,
)
from truthforge.models.state import TruthForgeState


def build_graph(deps: GraphDependencies, *, checkpointer: Any | None = None):
    builder = StateGraph(TruthForgeState)
    builder.add_node("initialize", make_initialize_run())
    builder.add_node("claim", make_claim_node(deps))
    builder.add_node("baseline_claim", make_baseline_claim_node())
    builder.add_node("baseline", make_baseline_node(deps))
    builder.add_node("memory", make_memory_node(deps))
    builder.add_node("evidence", make_evidence_node(deps))
    builder.add_node("credibility", make_credibility_node(deps))
    builder.add_node("timeline", make_timeline_node(deps))
    builder.add_node("contradiction", make_contradiction_node(deps))
    builder.add_node("verdict", make_verdict_node(deps))
    builder.add_node("red_team", make_red_team_node(deps))
    builder.add_node("revision_increment", make_revision_increment_node())
    builder.add_node("memory_commit", make_memory_commit_node(deps))
    builder.add_node("explanation", make_explanation_node(deps))
    builder.add_node("citation_guard", make_citation_guard_node(deps))
    builder.add_node("citation_repair", make_citation_repair_node())
    builder.add_node("citation_downgrade", make_citation_downgrade_node(deps))
    builder.add_node("formatter", make_formatter_node(deps))
    builder.add_edge(START, "initialize")
    builder.add_conditional_edges(
        "initialize",
        route_after_initialize,
        {"baseline_claim": "baseline_claim", "claim": "claim"},
    )
    builder.add_conditional_edges(
        "claim",
        route_after_claim,
        {"baseline": "baseline", "memory": "memory"},
    )
    builder.add_edge("baseline_claim", "baseline")
    builder.add_edge("baseline", "citation_guard")
    builder.add_edge("memory", "evidence")
    builder.add_conditional_edges(
        "evidence",
        route_after_evidence,
        {"evidence": "evidence", "credibility": "credibility"},
    )
    builder.add_edge("credibility", "timeline")
    builder.add_edge("timeline", "contradiction")
    builder.add_edge("contradiction", "verdict")
    builder.add_conditional_edges(
        "verdict",
        route_after_verdict,
        {"red_team": "red_team", "explanation": "explanation"},
    )
    builder.add_conditional_edges(
        "red_team",
        route_after_red_team,
        {
            "evidence": "revision_increment",
            "verdict": "revision_increment",
            "explanation": "explanation",
        },
    )
    builder.add_conditional_edges(
        "revision_increment",
        lambda state: (
            "evidence"
            if any(
                issue.resolution == "pending" and issue.recommended_route == "evidence"
                for issue in state.get("red_team_issues", [])
            )
            else "verdict"
        ),
        {"evidence": "evidence", "verdict": "verdict"},
    )
    builder.add_edge("explanation", "citation_guard")
    builder.add_conditional_edges(
        "citation_guard",
        route_after_citation_guard,
        {
            "formatter": "formatter",
            "citation_repair": "citation_repair",
            "citation_downgrade": "citation_downgrade",
        },
    )
    builder.add_edge("citation_repair", "explanation")
    builder.add_conditional_edges(
        "citation_downgrade",
        route_after_citation_guard,
        {
            "formatter": "formatter",
            "citation_repair": "citation_repair",
            "citation_downgrade": "citation_downgrade",
        },
    )
    builder.add_edge("formatter", "memory_commit")
    builder.add_edge("memory_commit", END)
    return builder.compile(checkpointer=checkpointer)
