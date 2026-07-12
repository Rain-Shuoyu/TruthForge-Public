"""LangGraph assembly for the TruthForge verification workflow."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from langgraph.graph import END, START, StateGraph

from truthforge.agents import (
    BaselineAgent,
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
from truthforge.models.domain import Claim, ClaimVerdict, KeyConclusion, Source, Verdict
from truthforge.models.state import TruthForgeState
from truthforge.observability import RunLogger
from truthforge.services.citation_guard import CitationGuard
from truthforge.services.config import Settings, load_prompts
from truthforge.services.evidence_registry import EvidenceRegistry
from truthforge.services.live_snapshot_store import LiveSnapshotStore
from truthforge.services.model_factory import create_model
from truthforge.services.report_formatter import ReportFormatter
from truthforge.services.source_manifest import load_source_manifest
from truthforge.tools import (
    CredibilityTool,
    RagTool,
    TavilySearchProvider,
    TextExtractTool,
    TimelineTool,
    WebSearchTool,
)
from truthforge.tools.vector import tokenize


@dataclass
class GraphDependencies:
    settings: Settings
    logger: RunLogger
    baseline_agent: BaselineAgent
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
    text_extract_tool: TextExtractTool
    live_snapshot_store: LiveSnapshotStore
    credibility_tool: CredibilityTool
    timeline_tool: TimelineTool
    evidence_registry: EvidenceRegistry
    citation_guard: CitationGuard
    report_formatter: ReportFormatter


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
    manifest = load_source_manifest(settings.code_root)
    provider = (
        TavilySearchProvider(settings.tavily_api_key)
        if settings.search_provider == "tavily" and settings.tavily_api_key
        else None
    )
    return GraphDependencies(
        settings=settings,
        logger=logger,
        baseline_agent=BaselineAgent(context),
        claim_agent=ClaimAgent(context),
        evidence_agent=EvidenceAgent(context),
        credibility_agent=CredibilityAgent(context),
        timeline_agent=TimelineAgent(context),
        contradiction_agent=ContradictionAgent(context),
        verdict_agent=VerdictAgent(context),
        red_team_agent=RedTeamAgent(context),
        explanation_agent=ExplanationAgent(context),
        rag_tool=RagTool(runtime / "chroma_knowledge", settings.code_root),
        memory_tool=create_case_memory(runtime),
        web_tool=WebSearchTool(
            settings.runtime_dir / "search_cache" / "live_searches.json",
            provider,
            fixture_cache_path=settings.code_root / "data" / "search_cache" / "demo_searches.json",
            max_results=settings.max_search_results,
        ),
        text_extract_tool=TextExtractTool(timeout_seconds=settings.text_extract_timeout_seconds),
        live_snapshot_store=LiveSnapshotStore(settings.code_root),
        credibility_tool=CredibilityTool(settings.code_root / "config" / "source_rules.yaml"),
        timeline_tool=TimelineTool(),
        evidence_registry=EvidenceRegistry(manifest),
        citation_guard=CitationGuard(settings.code_root),
        report_formatter=ReportFormatter(),
    )


def build_graph(deps: GraphDependencies, *, checkpointer: Any | None = None):
    def fallback_verdict(claims: list[Claim]) -> Verdict:
        claim_results = [
            ClaimVerdict(
                claim_id=claim.id,
                label="缺乏证据",
                confidence=0.15,
                rationale="模型裁决不可用，当前无法基于可追溯证据给出确定性判断。",
                missing_evidence=["模型裁决不可用"],
            )
            for claim in claims
        ]
        return Verdict(
            label="缺乏证据",
            confidence=0.15,
            reasoning_summary="模型裁决不可用，输出受限为证据不足。",
            claim_results=claim_results,
            unresolved_claim_ids=[item.claim_id for item in claim_results],
        )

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

    def baseline_node(state: TruthForgeState) -> dict[str, Any]:
        claim = state["claims"][0]
        allowed_source_ids = (
            set(state["run_options"]["allowed_source_ids"])
            if state["run_options"].get("allowed_source_ids") is not None
            else None
        )
        rag_result = deps.rag_tool.search(
            claim.text,
            top_k=state["run_options"]["rag_top_k"],
            allowed_source_ids=allowed_source_ids,
        )
        deps.logger.emit(
            "tool_call",
            node="baseline",
            tool_name=rag_result.tool_name,
            input_refs=[claim.id],
            message=rag_result.input_summary,
        )
        deps.logger.emit(
            "tool_result",
            node="baseline",
            tool_name=rag_result.tool_name,
            output_refs=[item.source.id for item in rag_result.items],
            latency_ms=rag_result.duration_ms,
            status="ok" if rag_result.status != "error" else "error",
            message=rag_result.error_code,
        )
        web_result = deps.web_tool.search(
            claim.text,
            mode=state["run_options"]["search_mode"],
            cache_key=state["run_options"].get("case_key"),
        )
        deps.logger.emit(
            "tool_call",
            node="baseline",
            tool_name=web_result.tool_name,
            input_refs=[claim.id],
            message=web_result.input_summary,
        )
        deps.logger.emit(
            "tool_result",
            node="baseline",
            tool_name=web_result.tool_name,
            output_refs=[item.source.id for item in web_result.items],
            latency_ms=web_result.duration_ms,
            status="ok" if web_result.status != "error" else "error",
            message=web_result.error_code,
        )
        sources: dict[str, Source] = {}
        evidence = []
        for item in rag_result.items:
            source, registered = deps.evidence_registry.register(
                claim.id,
                item,
                tool_call_id=rag_result.tool_call_id,
                extraction_method="rag",
            )
            sources[source.id] = source
            evidence.append(registered)
        for item in web_result.items:
            source, registered = deps.evidence_registry.register(
                claim.id,
                item,
                tool_call_id=web_result.tool_call_id,
                extraction_method="web_search",
            )
            sources[source.id] = source
            if registered.id not in {entry.id for entry in evidence}:
                evidence.append(registered)
        assessments = [
            deps.credibility_tool.assess(item.id, sources[item.source_id]) for item in evidence
        ]
        try:
            verdict = deps.baseline_agent.decide(
                state["user_query"],
                evidence,
                assessments,
                fake_model=state["run_options"]["fake_model"],
            )
        except Exception as error:
            deps.logger.emit(
                "route",
                node="baseline",
                agent_id="baseline",
                route_reason="baseline agent failed; downgrade to insufficient evidence",
                status="error",
                message=type(error).__name__,
            )
            verdict = fallback_verdict([claim])
            warnings = [*state.get("warnings", []), f"baseline:{type(error).__name__}"]
        else:
            warnings = state.get("warnings", [])
        conclusions = [
            KeyConclusion(
                conclusion_id="K001",
                claim_id=result.claim_id,
                text=result.rationale,
                evidence_ids=result.evidence_ids,
                support_status="supported" if result.evidence_ids else "insufficient_evidence",
            )
            for result in verdict.claim_results
        ]
        return {
            "sources": sources,
            "evidence_pool": evidence,
            "credibility_assessments": assessments,
            "claims": [claim],
            "initial_verdict": verdict,
            "final_verdict": verdict,
            "key_conclusions": conclusions,
            "evidence_finished_claim_ids": [claim.id],
            "warnings": warnings,
        }

    def route_after_initialize(state: TruthForgeState) -> str:
        return (
            "baseline_claim" if state["run_options"].get("run_mode") == "single_agent" else "claim"
        )

    def route_after_claim(state: TruthForgeState) -> str:
        return "baseline" if state["run_options"].get("run_mode") == "single_agent" else "memory"

    def memory_node(state: TruthForgeState) -> dict[str, Any]:
        if not state["run_options"].get("enable_case_memory", True):
            deps.logger.emit(
                "route",
                node="memory_recall",
                route_reason="case memory disabled by run profile",
            )
            return {"memory_hits": []}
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
        rag_searched = state.get("search_steps", {}).get(claim.id, 0) > 0
        has_web = any(item.extraction_method == "web_search" for item in existing)
        rag_evidence_sufficient = claim.id not in forced and any(
            item.extraction_method == "rag" and item.relevance >= 0.5 and item.directness >= 0.65
            for item in existing
        )
        try:
            action = deps.evidence_agent.plan(
                claim,
                has_rag_evidence=has_rag,
                rag_searched=rag_searched,
                has_web_evidence=has_web,
                rag_evidence_sufficient=rag_evidence_sufficient,
                web_calls=state.get("web_calls", {}).get(claim.id, 0),
                max_web_calls=state["run_options"]["max_web_calls_per_claim"],
                memory_hits=state.get("memory_hits", []),
                fake_model=state["run_options"]["fake_model"],
            )
        except Exception as error:
            deps.logger.emit(
                "route",
                node="evidence",
                agent_id="evidence",
                route_reason="evidence planner failed; stop bounded retrieval",
                input_refs=[claim.id],
                status="error",
                message=type(error).__name__,
            )
            return {
                "evidence_finished_claim_ids": [*finished, claim.id],
                "warnings": [*state.get("warnings", []), f"evidence:{type(error).__name__}"],
            }
        if action.action == "web_search" and state.get("web_calls", {}).get(claim.id, 0) >= state[
            "run_options"
        ]["max_web_calls_per_claim"]:
            action = action.model_copy(
                update={
                    "action": "finish",
                    "action_reason": "已达到该主张的联网检索上限，转入现有证据审查。",
                }
            )
        if action.action == "rag_search" and state.get("search_steps", {}).get(claim.id, 0) >= state[
            "run_options"
        ]["max_search_steps_per_claim"]:
            action = action.model_copy(
                update={
                    "action": "finish",
                    "action_reason": "已达到该主张的检索步数上限，转入现有证据审查。",
                }
            )
        if not rag_searched and action.action != "rag_search":
            action = action.model_copy(
                update={
                    "action": "rag_search",
                    "action_reason": "当前 claim 尚无本地证据，按本地语料优先策略先执行 RAG。",
                }
            )
        deps.logger.emit(
            "route",
            node="evidence",
            agent_id="evidence",
            route_reason=action.action_reason,
            input_refs=[claim.id],
            memory_ids=action.memory_ids,
        )
        evidence_actions = [*state.get("evidence_actions", []), action]
        if action.action == "finish":
            return {
                "evidence_finished_claim_ids": [*finished, claim.id],
                "evidence_actions": evidence_actions,
                "forced_evidence_claim_ids": [
                    claim_id for claim_id in forced if claim_id != claim.id
                ],
            }
        if action.action == "rag_search":
            tool_result = deps.rag_tool.search(
                action.query,
                top_k=state["run_options"]["rag_top_k"],
                allowed_source_ids=(
                    set(state["run_options"]["allowed_source_ids"])
                    if state["run_options"].get("allowed_source_ids") is not None
                    else None
                ),
            )
            if (
                state["run_options"].get("allowed_source_ids") is None
                and any(word in claim.text for word in ("今天", "刚刚", "最新", "目前"))
            ):
                tool_result = tool_result.model_copy(update={"items": []})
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
        if action.action == "web_search":
            for item in tool_result.items:
                source, registered = deps.evidence_registry.register(
                    claim.id,
                    item,
                    tool_call_id=tool_result.tool_call_id,
                    extraction_method="web_search",
                )
                sources[source.id] = source
                if registered.id not in {entry.id for entry in evidence}:
                    evidence.append(registered)
            extracted_entries: list[dict[str, str]] = []
            extract_candidates = sorted(
                tool_result.items,
                key=lambda item: (not bool(item.raw_content), -item.relevance),
            )[: deps.settings.max_extracts_per_search]
            for item in extract_candidates:
                cached_content = (
                    deps.live_snapshot_store.read(item.source) if tool_result.cache_hit else None
                )
                if cached_content:
                    extracted = item.model_copy(
                        update={"quote": cached_content, "raw_content": None, "directness": 0.8}
                    )
                    extraction_call_id = tool_result.tool_call_id
                elif item.raw_content and len(item.raw_content.strip()) >= 200:
                    extracted = item.model_copy(
                        update={
                            "quote": item.raw_content,
                            "raw_content": None,
                            "directness": 0.8,
                        }
                    )
                    extraction_call_id = tool_result.tool_call_id
                else:
                    extract_result = deps.text_extract_tool.extract(item.source)
                    deps.logger.emit(
                        "tool_call",
                        node="evidence",
                        tool_name=extract_result.tool_name,
                        input_refs=[item.source.id],
                    )
                    deps.logger.emit(
                        "tool_result",
                        node="evidence",
                        tool_name=extract_result.tool_name,
                        output_refs=[entry.source.id for entry in extract_result.items],
                        latency_ms=extract_result.duration_ms,
                        status="ok" if extract_result.status != "error" else "error",
                        message=extract_result.error_code,
                    )
                    if extract_result.status != "ok" or not extract_result.items:
                        continue
                    extracted = extract_result.items[0]
                    extraction_call_id = extract_result.tool_call_id
                snapshot_source = (
                    extracted.source
                    if cached_content
                    else deps.live_snapshot_store.persist(extracted.source, extracted.quote)
                )
                extracted = extracted.model_copy(update={"source": snapshot_source})
                source, registered = deps.evidence_registry.register(
                    claim.id,
                    extracted,
                    tool_call_id=extraction_call_id,
                    extraction_method="text_extract",
                )
                sources[source.id] = source
                if registered.id not in {entry.id for entry in evidence}:
                    evidence.append(registered)
                extracted_entries.append(
                    {
                        "title": source.title,
                        "url": source.locator,
                        "snippet": extracted.quote[:500],
                        "source_type": source.source_type,
                        "publisher": source.publisher or "",
                        "published_at": source.published_at or "",
                        "provider": source.provider or "tavily",
                        "raw_content": "",
                        "snapshot_path": source.snapshot_path or "",
                        "content_hash": source.content_hash or "",
                        "stance": "neutral",
                    }
                )
            if state["run_options"]["search_mode"] == "auto" and extracted_entries:
                deps.web_tool.store_cache(action.query, extracted_entries)
        else:
            rag_items = tool_result.items
            if (
                action.action == "rag_search"
                and state["run_options"].get("allowed_source_ids") is None
                and any(word in claim.text for word in ("今天", "刚刚", "最新", "目前"))
            ):
                query_tokens = set(tokenize(claim.text))
                rag_items = [
                    item
                    for item in rag_items
                    if len(query_tokens & set(tokenize(item.quote))) >= 2
                ]
            for item in rag_items:
                source, registered = deps.evidence_registry.register(
                    claim.id,
                    item,
                    tool_call_id=tool_result.tool_call_id,
                    extraction_method=method,
                )
                sources[source.id] = source
                if registered.id not in {entry.id for entry in evidence}:
                    evidence.append(registered)
        steps = dict(state.get("search_steps", {}))
        steps[claim.id] = steps.get(claim.id, 0) + 1
        web_calls = dict(state.get("web_calls", {}))
        if action.action == "web_search":
            web_calls[claim.id] = web_calls.get(claim.id, 0) + 1
        update: dict[str, Any] = {
            "sources": sources,
            "evidence_pool": evidence,
            "evidence_actions": evidence_actions,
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
            "agent_reviews": [*state.get("agent_reviews", []), review],
        }

    def timeline_node(state: TruthForgeState) -> dict[str, Any]:
        events = deps.timeline_tool.extract_events(state.get("evidence_pool", []))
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
            "agent_reviews": [*state.get("agent_reviews", []), review],
        }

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
            "agent_reviews": [*state.get("agent_reviews", []), review],
        }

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

    def route_after_verdict(state: TruthForgeState) -> str:
        return "red_team" if state["run_options"].get("enable_reflection", True) else "explanation"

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

    def route_citation_guard(state: TruthForgeState) -> str:
        if state.get("citation_guard_passed"):
            return "formatter"
        if state.get("citation_repair_count", 0) < 1:
            return "citation_repair"
        return "citation_downgrade"

    def citation_repair_node(state: TruthForgeState) -> dict[str, Any]:
        return {"citation_repair_count": state.get("citation_repair_count", 0) + 1}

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

    builder = StateGraph(TruthForgeState)
    builder.add_node("initialize", initialize_run)
    builder.add_node("claim", claim_node)
    builder.add_node("baseline_claim", baseline_claim_node)
    builder.add_node("baseline", baseline_node)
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
    builder.add_node("citation_guard", citation_guard_node)
    builder.add_node("citation_repair", citation_repair_node)
    builder.add_node("citation_downgrade", citation_downgrade_node)
    builder.add_node("formatter", formatter_node)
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
    builder.add_conditional_edges(
        "verdict",
        route_after_verdict,
        {"red_team": "red_team", "explanation": "explanation"},
    )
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
    builder.add_edge("explanation", "citation_guard")
    builder.add_conditional_edges(
        "citation_guard",
        route_citation_guard,
        {
            "formatter": "formatter",
            "citation_repair": "citation_repair",
            "citation_downgrade": "citation_downgrade",
        },
    )
    builder.add_edge("citation_repair", "explanation")
    builder.add_edge("citation_downgrade", "formatter")
    builder.add_edge("formatter", "memory_commit")
    builder.add_edge("memory_commit", END)
    return builder.compile(checkpointer=checkpointer)
