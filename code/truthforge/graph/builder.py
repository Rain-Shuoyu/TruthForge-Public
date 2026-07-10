"""LangGraph assembly for the TruthForge verification workflow."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Any

from langgraph.graph import END, START, StateGraph

from truthforge.agents import (
    ClaimAgent,
    ContradictionAgent,
    CredibilityAgent,
    EvidenceAgent,
    ExplanationAgent,
    RedTeamAgent,
    TimelineAgent,
    VerdictAgent,
)
from truthforge.agents.base import AgentContext
from truthforge.memory import create_case_memory
from truthforge.models.domain import Evidence, Source
from truthforge.models.state import TruthForgeState
from truthforge.observability import RunLogger
from truthforge.services.config import Settings, load_prompts
from truthforge.services.model_factory import create_model
from truthforge.tools import CredibilityTool, RagTool, TimelineTool, WebSearchTool


@dataclass
class GraphDependencies:
    settings: Settings
    logger: RunLogger
    claim_agent: ClaimAgent
    evidence_agent: EvidenceAgent
    credibility_agent: CredibilityAgent
    timeline_agent: TimelineAgent
    contradiction_agent: ContradictionAgent
    verdict_agent: VerdictAgent
    red_team_agent: RedTeamAgent
    explanation_agent: ExplanationAgent
    rag_tool: RagTool
    memory_tool: Any
    web_tool: WebSearchTool
    credibility_tool: CredibilityTool
    timeline_tool: TimelineTool


def create_dependencies(
    settings: Settings, *, run_id: str, thread_id: str, fake_model: bool
) -> GraphDependencies:
    logger = RunLogger(settings.code_root / "outputs" / "logs", run_id, thread_id)
    context = AgentContext(
        model=create_model(settings, fake_model=fake_model),
        prompts=load_prompts(),
        logger=logger,
    )
    runtime = settings.runtime_dir
    return GraphDependencies(
        settings=settings,
        logger=logger,
        claim_agent=ClaimAgent(context),
        evidence_agent=EvidenceAgent(context),
        credibility_agent=CredibilityAgent(context),
        timeline_agent=TimelineAgent(context),
        contradiction_agent=ContradictionAgent(context),
        verdict_agent=VerdictAgent(context),
        red_team_agent=RedTeamAgent(context),
        explanation_agent=ExplanationAgent(context),
        rag_tool=RagTool(runtime / "chroma_knowledge", settings.code_root / "data" / "rag_docs"),
        memory_tool=create_case_memory(runtime),
        web_tool=WebSearchTool(settings.code_root / "data" / "search_cache" / "demo_searches.json"),
        credibility_tool=CredibilityTool(settings.code_root / "config" / "source_rules.yaml"),
        timeline_tool=TimelineTool(),
    )


def build_graph(deps: GraphDependencies, *, checkpointer: Any | None = None):
    def initialize_run(state: TruthForgeState) -> dict[str, Any]:
        return {
            "revision_count": state.get("revision_count", 0),
            "search_steps": state.get("search_steps", {}),
            "web_calls": state.get("web_calls", {}),
            "evidence_pool": state.get("evidence_pool", []),
            "agent_reviews": state.get("agent_reviews", []),
            "evidence_finished_claim_ids": state.get("evidence_finished_claim_ids", []),
            "forced_evidence_claim_ids": state.get("forced_evidence_claim_ids", []),
            "sources": state.get("sources", {}),
            "warnings": state.get("warnings", []),
            "tool_errors": state.get("tool_errors", []),
            "trace_refs": state.get("trace_refs", []),
            "status": "running",
        }

    def claim_node(state: TruthForgeState) -> dict[str, Any]:
        result = deps.claim_agent.run(
            state["user_query"], fake_model=state["run_options"]["fake_model"]
        )
        return {"claims": result.claims}

    def memory_node(state: TruthForgeState) -> dict[str, Any]:
        hits = deps.memory_tool.search(
            state["user_query"], limit=state["run_options"]["memory_top_k"]
        )
        deps.logger.emit(
            "tool_result",
            node="memory_recall",
            tool_name="case_memory_search",
            input_refs=["user_query"],
            output_refs=[hit.memory_id for hit in hits],
            memory_ids=[hit.memory_id for hit in hits],
        )
        return {"memory_hits": hits}

    def evidence_node(state: TruthForgeState) -> dict[str, Any]:
        claims = state["claims"]
        finished = set(state.get("evidence_finished_claim_ids", []))
        forced = set(state.get("forced_evidence_claim_ids", []))
        claim = next(
            (item for item in claims if item.id not in finished or item.id in forced),
            None,
        )
        if claim is None:
            return {}
        existing = [item for item in state.get("evidence_pool", []) if item.claim_id == claim.id]
        has_rag = any(item.extraction_method == "rag" for item in existing)
        has_web = any(item.extraction_method == "web_search" for item in existing)
        rag_evidence_sufficient = claim.id not in forced and any(
            item.extraction_method == "rag" and item.relevance >= 0.5 and item.directness >= 0.65
            for item in existing
        )
        action = deps.evidence_agent.plan(
            claim,
            has_rag_evidence=has_rag,
            has_web_evidence=has_web,
            rag_evidence_sufficient=rag_evidence_sufficient,
            web_calls=state.get("web_calls", {}).get(claim.id, 0),
            max_web_calls=state["run_options"]["max_web_calls_per_claim"],
            memory_hits=state.get("memory_hits", []),
            fake_model=state["run_options"]["fake_model"],
        )
        deps.logger.emit(
            "route",
            node="evidence",
            agent_id="evidence",
            route_reason=action.action_reason,
            input_refs=[claim.id],
            memory_ids=[hit.memory_id for hit in state.get("memory_hits", [])],
        )
        if action.action == "finish":
            return {
                "evidence_finished_claim_ids": [*finished, claim.id],
                "forced_evidence_claim_ids": [
                    claim_id for claim_id in forced if claim_id != claim.id
                ],
            }
        if action.action == "rag_search":
            tool_result = deps.rag_tool.search(
                action.query, top_k=state["run_options"]["rag_top_k"]
            )
            method = "rag"
        else:
            tool_result = deps.web_tool.search(
                action.query,
                mode=state["run_options"]["search_mode"],
                cache_key=state["run_options"].get("case_key"),
            )
            method = "web_search"
        deps.logger.emit(
            "tool_call",
            node="evidence",
            tool_name=tool_result.tool_name,
            input_refs=[claim.id],
            message=tool_result.input_summary,
        )
        deps.logger.emit(
            "tool_result",
            node="evidence",
            tool_name=tool_result.tool_name,
            output_refs=[item.source.id for item in tool_result.items],
            latency_ms=tool_result.duration_ms,
            status="ok" if tool_result.status != "error" else "error",
            message=tool_result.error_code,
        )
        sources = dict(state.get("sources", {}))
        evidence = list(state.get("evidence_pool", []))
        for item in tool_result.items:
            sources[item.source.id] = item.source
            evidence.append(
                Evidence(
                    id=f"E_{uuid.uuid4().hex[:10]}",
                    claim_id=claim.id,
                    source_id=item.source.id,
                    quote=item.quote,
                    stance=item.stance,
                    directness=item.directness,
                    date=item.source.published_at,
                    extraction_method=method,
                    relevance=item.relevance,
                )
            )
        steps = dict(state.get("search_steps", {}))
        steps[claim.id] = steps.get(claim.id, 0) + 1
        web_calls = dict(state.get("web_calls", {}))
        if action.action == "web_search":
            web_calls[claim.id] = web_calls.get(claim.id, 0) + 1
        update: dict[str, Any] = {
            "sources": sources,
            "evidence_pool": evidence,
            "search_steps": steps,
            "web_calls": web_calls,
        }
        if tool_result.status == "error":
            update["tool_errors"] = [
                *state.get("tool_errors", []),
                f"{tool_result.tool_name}:{tool_result.error_code}",
            ]
        if steps[claim.id] >= state["run_options"]["max_search_steps_per_claim"]:
            update["evidence_finished_claim_ids"] = [*finished, claim.id]
        return update

    def credibility_node(state: TruthForgeState) -> dict[str, Any]:
        sources: dict[str, Source] = state.get("sources", {})
        assessments = [
            deps.credibility_tool.assess(evidence.id, sources[evidence.source_id])
            for evidence in state.get("evidence_pool", [])
            if evidence.source_id in sources
        ]
        review = deps.credibility_agent.review(
            assessments, fake_model=state["run_options"]["fake_model"]
        )
        review.affected_claim_ids = sorted(
            {item.claim_id for item in state.get("evidence_pool", [])}
        )
        return {
            "credibility_assessments": assessments,
            "agent_reviews": [*state.get("agent_reviews", []), review],
        }

    def timeline_node(state: TruthForgeState) -> dict[str, Any]:
        events = deps.timeline_tool.extract_events(state.get("evidence_pool", []))
        claim_texts = {claim.id: claim.text for claim in state.get("claims", [])}
        conflicts = deps.timeline_tool.detect_conflicts(events, claim_texts=claim_texts)
        review = deps.timeline_agent.review(
            events, conflicts, fake_model=state["run_options"]["fake_model"]
        )
        return {
            "timeline_events": events,
            "timeline_conflicts": conflicts,
            "agent_reviews": [*state.get("agent_reviews", []), review],
        }

    def contradiction_node(state: TruthForgeState) -> dict[str, Any]:
        results, review = deps.contradiction_agent.analyze(
            state["claims"],
            state.get("evidence_pool", []),
            fake_model=state["run_options"]["fake_model"],
        )
        return {
            "contradictions": results,
            "agent_reviews": [*state.get("agent_reviews", []), review],
        }

    def verdict_node(state: TruthForgeState) -> dict[str, Any]:
        verdict = deps.verdict_agent.decide(
            state["claims"],
            state.get("evidence_pool", []),
            state.get("credibility_assessments", []),
            state.get("contradictions", []),
            state.get("timeline_conflicts", []),
            state.get("agent_reviews", []),
            state.get("red_team_issues", []),
            fake_model=state["run_options"]["fake_model"],
            is_revision="initial_verdict" in state,
        )
        return {"initial_verdict": state.get("initial_verdict", verdict), "final_verdict": verdict}

    def red_team_node(state: TruthForgeState) -> dict[str, Any]:
        issues = deps.red_team_agent.challenge(
            state["claims"], state["final_verdict"], fake_model=state["run_options"]["fake_model"]
        )
        return {"red_team_issues": issues}

    def route_red_team(state: TruthForgeState) -> str:
        issues = state.get("red_team_issues", [])
        revisions = state.get("revision_count", 0)
        maximum = state["run_options"]["max_revision_count"]
        if not issues or revisions >= maximum:
            reason = "无待处理红队问题或已达到修订上限，生成报告。"
            destination = "explanation"
        elif any(issue.recommended_route == "evidence" for issue in issues):
            reason = "红队指出关键缺失证据，返回有界检索。"
            destination = "evidence"
        else:
            reason = "红队要求收紧条件或措辞，修订裁决而不增加证据。"
            destination = "verdict"
        deps.logger.emit("route", node="red_team", agent_id="red_team", route_reason=reason)
        return destination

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

    def memory_commit_node(state: TruthForgeState) -> dict[str, Any]:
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

    def explanation_node(state: TruthForgeState) -> dict[str, Any]:
        output = deps.explanation_agent.write(
            state["final_verdict"],
            state.get("evidence_pool", []),
            state.get("sources", {}),
            state.get("timeline_conflicts", []),
            state.get("agent_reviews", []),
            fake_model=state["run_options"]["fake_model"],
        )
        return {
            "full_report": output.full_report,
            "short_report": output.short_report,
            "status": "completed",
            "unresolved_claim_ids": state["final_verdict"].unresolved_claim_ids,
        }

    builder = StateGraph(TruthForgeState)
    builder.add_node("initialize", initialize_run)
    builder.add_node("claim", claim_node)
    builder.add_node("memory", memory_node)
    builder.add_node("evidence", evidence_node)
    builder.add_node("credibility", credibility_node)
    builder.add_node("timeline", timeline_node)
    builder.add_node("contradiction", contradiction_node)
    builder.add_node("verdict", verdict_node)
    builder.add_node("red_team", red_team_node)
    builder.add_node("revision_increment", revision_increment)
    builder.add_node("memory_commit", memory_commit_node)
    builder.add_node("explanation", explanation_node)
    builder.add_edge(START, "initialize")
    builder.add_edge("initialize", "claim")
    builder.add_edge("claim", "memory")
    builder.add_edge("memory", "evidence")
    builder.add_conditional_edges(
        "evidence",
        lambda state: (
            "credibility"
            if {claim.id for claim in state.get("claims", [])}.issubset(
                set(state.get("evidence_finished_claim_ids", []))
            )
            else "evidence"
        ),
        {"evidence": "evidence", "credibility": "credibility"},
    )
    builder.add_edge("credibility", "timeline")
    builder.add_edge("timeline", "contradiction")
    builder.add_edge("contradiction", "verdict")
    builder.add_edge("verdict", "red_team")
    builder.add_conditional_edges(
        "red_team",
        route_red_team,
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
                issue.recommended_route == "evidence" for issue in state.get("red_team_issues", [])
            )
            else "verdict"
        ),
        {"evidence": "evidence", "verdict": "verdict"},
    )
    builder.add_edge("explanation", "memory_commit")
    builder.add_edge("memory_commit", END)
    return builder.compile(checkpointer=checkpointer)
