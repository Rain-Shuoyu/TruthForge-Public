"""TruthForge domain schemas."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from datetime import date as CalendarDate
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

VerdictLabel = Literal[
    "真实",
    "基本真实",
    "部分真实",
    "误导性表述",
    "缺乏证据",
    "基本不实",
    "虚假信息",
]
Stance = Literal["support", "against", "neutral"]
Priority = Literal["high", "medium", "low"]


def utc_now() -> datetime:
    return datetime.now(UTC)


class ClaimRequirement(BaseModel):
    id: str = ""
    text: str = Field(min_length=1)
    kind: Literal["required_evidence", "condition"]


class Claim(BaseModel):
    id: str
    text: str = Field(min_length=3)
    claim_type: str
    priority: Priority = "medium"
    required_evidence: list[str] = Field(default_factory=list)
    conditions: list[str] = Field(default_factory=list)
    requirements: list[ClaimRequirement] = Field(default_factory=list)

    @model_validator(mode="after")
    def normalize_requirements(self) -> Claim:
        if self.requirements:
            requirements: list[ClaimRequirement] = []
            counters = {"required_evidence": 0, "condition": 0}
            for requirement in self.requirements:
                normalized = requirement.text.strip()
                if not normalized:
                    raise ValueError("claim requirements must not be blank")
                counters[requirement.kind] += 1
                requirements.append(
                    requirement.model_copy(
                        update={
                            "id": f"{self.id}:{requirement.kind}:{counters[requirement.kind]}",
                            "text": normalized,
                        }
                    )
                )
            self.requirements = requirements
            self.required_evidence = [
                item.text for item in requirements if item.kind == "required_evidence"
            ]
            self.conditions = [item.text for item in requirements if item.kind == "condition"]
            return self
        requirements: list[ClaimRequirement] = []
        for kind, values in (
            ("required_evidence", self.required_evidence),
            ("condition", self.conditions),
        ):
            for index, text in enumerate(values, start=1):
                normalized = text.strip()
                if not normalized:
                    raise ValueError("claim requirements must not be blank")
                requirements.append(
                    ClaimRequirement(
                        id=f"{self.id}:{kind}:{index}",
                        text=normalized,
                        kind=kind,
                    )
                )
        self.requirements = requirements
        return self


class ClaimSet(BaseModel):
    claims: list[Claim] = Field(min_length=1)

    @model_validator(mode="after")
    def claim_ids_must_be_unique(self) -> ClaimSet:
        claim_ids = [claim.id for claim in self.claims]
        if len(claim_ids) != len(set(claim_ids)):
            raise ValueError("claim IDs must be unique")
        return self


class TemporalObservation(BaseModel):
    id: str
    role: Literal["event", "publication", "repost", "retrieval"]
    raw_value: str
    normalized_start: CalendarDate | None = None
    normalized_end: CalendarDate | None = None
    precision: Literal["day", "month", "year", "unknown"] = "unknown"
    basis: Literal[
        "manifest_declared",
        "structured_metadata",
        "source_text",
        "retrieval_timestamp",
        "review_annotation",
    ]
    status: Literal["asserted", "corroborated", "unresolved"] = "asserted"
    source_id: str
    evidence_id: str | None = None
    excerpt: str | None = None


class SourceRelationship(BaseModel):
    source_id: str
    related_source_id: str | None = None
    related_locator: str | None = None
    relation: Literal["original", "repost", "syndication", "quotation", "mirror", "unknown"]
    basis: Literal[
        "manifest_declared",
        "explicit_source_link",
        "canonical_url_match",
        "review_annotation",
        "unknown",
    ]
    status: Literal["confirmed", "suspected", "unresolved"] = "unresolved"


class Source(BaseModel):
    id: str
    title: str
    locator: str
    source_type: str = "unknown"
    publisher: str | None = None
    published_at: str | None = None
    retrieved_at: datetime = Field(default_factory=utc_now)
    is_original: bool = False
    has_original_link: bool = False
    is_anonymous: bool = False
    has_marketing_language: bool = False
    independence_group: str | None = None
    canonical_source_id: str | None = None
    relationships: list[SourceRelationship] = Field(default_factory=list)
    temporal_observations: list[TemporalObservation] = Field(default_factory=list)
    content_hash: str | None = None
    snapshot_path: str | None = None
    access_status: Literal["available", "temporarily_unavailable", "invalid", "not_checked"] = (
        "not_checked"
    )
    snapshot_status: Literal["stored", "missing", "corrupted"] = "missing"
    provider: str | None = None
    fact_ids: list[str] = Field(default_factory=list)


class RequirementSupport(BaseModel):
    requirement_id: str = Field(min_length=1)
    anchor: str = Field(min_length=3, max_length=600)
    rationale: str = Field(min_length=3)


class RequirementSupportVerification(BaseModel):
    claim_id: str
    source_id: str
    content_hash: str
    requirement_id: str
    anchor: str = Field(min_length=3, max_length=600)
    supported: bool
    reason: str = Field(min_length=3)


class EvidenceAdmission(BaseModel):
    claim_id: str
    source_id: str
    content_hash: str
    stage: Literal["rag_chunk", "web_candidate", "web_body"]
    decision: Literal["direct_evidence", "background_only", "irrelevant"]
    stance: Stance = "neutral"
    relevance: float = Field(ge=0.0, le=1.0)
    directness: float = Field(ge=0.0, le=1.0)
    covered_claim_elements: list[str] = Field(default_factory=list)
    missing_claim_elements: list[str] = Field(default_factory=list)
    requirement_supports: list[RequirementSupport] = Field(default_factory=list)
    covered_requirement_ids: list[str] = Field(default_factory=list)
    reason: str = Field(min_length=3)

    @property
    def is_registrable(self) -> bool:
        return self.decision == "direct_evidence"


class RetrievalCandidate(BaseModel):
    claim_id: str
    source_id: str
    stage: Literal["rag_chunk", "web_candidate"]
    title: str
    locator: str
    publisher: str | None = None
    quote: str = Field(min_length=1)
    content_hash: str
    raw_content_hash: str | None = None
    retrieval_reason: str | None = None


class Evidence(BaseModel):
    id: str
    claim_id: str
    source_id: str
    quote: str = Field(min_length=1)
    stance: Stance
    directness: float = Field(ge=0.0, le=1.0, default=0.5)
    date: str | None = None
    extraction_method: str
    relevance: float = Field(ge=0.0, le=1.0, default=0.5)
    status: Literal["valid", "snippet_only", "invalid", "withdrawn"] = "valid"
    tool_call_id: str | None = None
    chunk_id: str | None = None
    content_hash: str | None = None
    fact_ids: list[str] = Field(default_factory=list)
    independence_group: str | None = None
    temporal_observation_ids: list[str] = Field(default_factory=list)
    semantic_admission: EvidenceAdmission | None = None


class CredibilityAssessment(BaseModel):
    evidence_id: str
    source_id: str
    score: float = Field(ge=0.0, le=1.0)
    level: Literal["high", "medium", "low"]
    rule_version: str = "1.0"
    factors: dict[str, float] = Field(default_factory=dict)
    reason: str


class TimelineEvent(BaseModel):
    id: str
    claim_id: str
    evidence_id: str | None = None
    source_id: str | None = None
    observation_id: str | None = None
    role: Literal["event", "publication", "repost", "retrieval"] = "publication"
    event: str
    date: str | None = None
    normalized_start: CalendarDate | None = None
    normalized_end: CalendarDate | None = None
    precision: Literal["day", "month", "year", "unknown"] = "unknown"
    date_confidence: Literal["high", "medium", "low", "unknown"] = "unknown"


class TimelineConflict(BaseModel):
    id: str
    claim_id: str
    conflict_type: Literal[
        "date_reverse",
        "old_news_repost",
        "date_inconsistency",
        "date_uncertain",
        "event_publication_mismatch",
    ]
    description: str
    severity: Literal["high", "medium", "low"]
    certainty: Literal["confirmed", "possible", "unresolved"] = "confirmed"
    related_event_ids: list[str] = Field(default_factory=list)
    related_observation_ids: list[str] = Field(default_factory=list)


class Contradiction(BaseModel):
    id: str
    claim_id: str
    contradiction_type: str
    description: str
    related_evidence_ids: list[str] = Field(default_factory=list)
    severity: Literal["high", "medium", "low"] = "medium"


class AgentReview(BaseModel):
    agent_id: str
    summary: str = Field(min_length=3)
    affected_claim_ids: list[str] = Field(default_factory=list)


class HypothesisScore(BaseModel):
    claim_id: str
    hypothesis: str
    score: float = Field(ge=0.0, le=1.0)
    supporting_evidence_ids: list[str] = Field(default_factory=list)
    opposing_evidence_ids: list[str] = Field(default_factory=list)


class ClaimVerdict(BaseModel):
    claim_id: str
    label: VerdictLabel
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str
    evidence_ids: list[str] = Field(default_factory=list)
    missing_evidence: list[str] = Field(default_factory=list)


class Verdict(BaseModel):
    label: VerdictLabel
    confidence: float = Field(ge=0.0, le=1.0)
    reasoning_summary: str
    claim_results: list[ClaimVerdict] = Field(default_factory=list)
    unresolved_claim_ids: list[str] = Field(default_factory=list)
    revision_summary: str | None = None


class ReviewDecision(BaseModel):
    id: str
    run_id: str
    target_type: Literal["claim", "evidence", "source", "citation", "date"]
    target_id: str
    decision: Literal[
        "confirmed",
        "needs_evidence",
        "same_origin",
        "date_uncertain",
        "request_downgrade",
    ]
    note: str = Field(min_length=1)
    created_at: datetime = Field(default_factory=utc_now)

    @field_validator("id", "run_id", "target_id", "note")
    @classmethod
    def review_fields_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("review fields must not be blank")
        return value


class RedTeamIssue(BaseModel):
    id: str
    category: Literal["missing_evidence", "overconfidence", "condition", "conflict", "wording"]
    description: str
    severity: Literal["high", "medium", "low"]
    claim_id: str | None = None
    recommended_route: Literal["evidence", "verdict", "none"] = "none"
    baseline_confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    resolution: Literal["pending", "addressed", "unresolved", "blocked"] = "pending"
    resolution_reason: str | None = None


class MemoryHit(BaseModel):
    memory_id: str
    similarity: float = Field(ge=0.0, le=1.0)
    title: str
    strategy: list[str] = Field(default_factory=list)
    quality_status: Literal["provisional", "verified"] = "provisional"


class ToolItem(BaseModel):
    source: Source
    quote: str
    raw_content: str | None = None
    chunk_id: str | None = None
    stance: Stance
    relevance: float = Field(ge=0.0, le=1.0, default=0.5)
    directness: float = Field(ge=0.0, le=1.0, default=0.5)
    retrieval_reason: str | None = None
    semantic_admission: EvidenceAdmission | None = None

    @property
    def content_hash(self) -> str:
        return f"sha256:{hashlib.sha256(self.quote.encode('utf-8')).hexdigest()}"


class ToolResult(BaseModel):
    tool_call_id: str
    tool_name: str
    status: Literal["ok", "empty", "error"]
    input_summary: str
    items: list[ToolItem] = Field(default_factory=list)
    error_code: str | None = None
    cache_hit: bool = False
    started_at: datetime = Field(default_factory=utc_now)
    duration_ms: int = Field(ge=0, default=0)


class EvidenceAction(BaseModel):
    action: Literal["rag_search", "web_search", "finish"]
    claim_id: str
    query: str
    action_reason: str = Field(min_length=3)
    memory_strategy_applied: bool = False
    memory_ids: list[str] = Field(default_factory=list)


class EvidenceExcerpt(BaseModel):
    evidence_id: str = Field(min_length=1)
    text: str = Field(min_length=3, max_length=240)


class KeyConclusion(BaseModel):
    conclusion_id: str
    claim_id: str
    text: str = Field(min_length=3)
    evidence_ids: list[str] = Field(default_factory=list)
    evidence_excerpts: list[EvidenceExcerpt] = Field(default_factory=list)
    support_status: Literal["supported", "partially_supported", "insufficient_evidence"]


class ExplanationOutput(BaseModel):
    key_conclusions: list[KeyConclusion] = Field(default_factory=list)
    limitations: list[str] = Field(default_factory=list)
    short_report: str


class CitationIssue(BaseModel):
    code: str
    conclusion_id: str | None = None
    claim_id: str | None = None
    evidence_id: str | None = None
    message: str


class CitationGuardResult(BaseModel):
    passed: bool
    issues: list[CitationIssue] = Field(default_factory=list)
    allowed_evidence_by_claim: dict[str, list[str]] = Field(default_factory=dict)
    downgraded_claim_ids: list[str] = Field(default_factory=list)


class AgentEvent(BaseModel):
    event_id: str
    event_type: Literal[
        "agent_start", "agent_end", "model_call", "tool_call", "tool_result", "route"
    ]
    run_id: str
    thread_id: str
    timestamp: datetime = Field(default_factory=utc_now)
    node: str | None = None
    agent_id: str | None = None
    tool_name: str | None = None
    prompt_version: str | None = None
    input_refs: list[str] = Field(default_factory=list)
    output_refs: list[str] = Field(default_factory=list)
    route_reason: str | None = None
    memory_ids: list[str] = Field(default_factory=list)
    latency_ms: int | None = None
    status: Literal["started", "ok", "error"] = "ok"
    message: str | None = None

    @field_validator("event_id", "run_id", "thread_id")
    @classmethod
    def identifier_must_not_be_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("identifier must not be blank")
        return value
