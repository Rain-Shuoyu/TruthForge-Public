"""Dependency composition for the TruthForge workflow graph."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from truthforge.agents import (
    BaselineAgent,
    ClaimAgent,
    ContradictionAgent,
    CredibilityAgent,
    EvidenceAdmissionAgent,
    EvidenceAgent,
    ExplanationAgent,
    RedTeamAgent,
    RequirementSupportAgent,
    TimelineAgent,
    VerdictAgent,
)
from truthforge.agents.base import AgentContext
from truthforge.memory import create_case_memory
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


@dataclass
class GraphDependencies:
    settings: Settings
    logger: RunLogger
    baseline_agent: BaselineAgent
    claim_agent: ClaimAgent
    evidence_agent: EvidenceAgent
    evidence_admission_agent: EvidenceAdmissionAgent
    requirement_support_agent: RequirementSupportAgent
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
    settings: Settings,
    *,
    run_id: str,
    thread_id: str,
    fake_model: bool,
    event_callback: Callable[[dict[str, Any]], None] | None = None,
) -> GraphDependencies:
    logger = RunLogger(
        settings.code_root / "outputs" / "logs", run_id, thread_id, event_callback=event_callback
    )
    context = AgentContext(
        model=create_model(settings, fake_model=fake_model),
        prompts=load_prompts(),
        logger=logger,
    )
    runtime = settings.runtime_dir
    manifest = load_source_manifest(settings.code_root)
    provider = (
        TavilySearchProvider(
            settings.tavily_api_key,
            search_depth=settings.tavily_search_depth,
        )
        if settings.search_provider == "tavily" and settings.tavily_api_key
        else None
    )
    return GraphDependencies(
        settings=settings,
        logger=logger,
        baseline_agent=BaselineAgent(context),
        claim_agent=ClaimAgent(context),
        evidence_agent=EvidenceAgent(context),
        evidence_admission_agent=EvidenceAdmissionAgent(context),
        requirement_support_agent=RequirementSupportAgent(context),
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
