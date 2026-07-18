"""LangGraph state contracts for TruthForge."""

from __future__ import annotations

from typing import TypedDict

from truthforge.models.domain import (
    AgentReview,
    CitationIssue,
    Claim,
    Contradiction,
    CredibilityAssessment,
    Evidence,
    EvidenceAction,
    EvidenceAdmission,
    HypothesisScore,
    KeyConclusion,
    MemoryHit,
    RedTeamIssue,
    RetrievalCandidate,
    TimelineConflict,
    TimelineEvent,
    Verdict,
)


class RunOptions(TypedDict, total=False):
    case_key: str | None
    search_mode: str
    max_search_steps_per_claim: int
    max_web_calls_per_claim: int
    max_forced_web_calls_per_claim: int
    max_revision_count: int
    max_total_graph_steps: int
    rag_top_k: int
    allowed_source_ids: list[str] | None
    memory_top_k: int
    fake_model: bool
    profile: str
    enable_reflection: bool
    enable_case_memory: bool
    memory_commit_enabled: bool
    run_mode: str
    evaluation_mode: bool


class TruthForgeState(TypedDict, total=False):
    run_id: str
    thread_id: str
    user_query: str
    run_options: RunOptions
    claims: list[Claim]
    memory_hits: list[MemoryHit]
    evidence_finished_claim_ids: list[str]
    evidence_actions: list[EvidenceAction]
    forced_evidence_claim_ids: list[str]
    forced_web_calls: dict[str, int]
    forced_evidence_outcomes: dict[str, str]
    retrieval_outcomes: dict[str, dict[str, object]]
    retrieval_candidates: list[RetrievalCandidate]
    evidence_admissions: list[EvidenceAdmission]
    sources: dict[str, object]
    evidence_pool: list[Evidence]
    key_conclusions: list[KeyConclusion]
    citation_errors: list[CitationIssue]
    citation_issue_history: list[CitationIssue]
    citation_downgraded_claim_ids: list[str]
    allowed_evidence_by_claim: dict[str, list[str]]
    citation_repair_count: int
    citation_guard_passed: bool
    credibility_assessments: list[CredibilityAssessment]
    agent_reviews: list[AgentReview]
    timeline_events: list[TimelineEvent]
    timeline_conflicts: list[TimelineConflict]
    contradictions: list[Contradiction]
    hypothesis_scores: list[HypothesisScore]
    initial_verdict: Verdict
    red_team_issues: list[RedTeamIssue]
    final_verdict: Verdict
    revision_count: int
    search_steps: dict[str, int]
    web_calls: dict[str, int]
    tool_errors: list[str]
    unresolved_claim_ids: list[str]
    full_report: str
    short_report: str
    status: str
    warnings: list[str]
    trace_refs: list[str]
