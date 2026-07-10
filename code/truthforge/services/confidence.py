"""Confidence aggregation that remains reproducible without model arithmetic."""

from __future__ import annotations

from collections import defaultdict

from truthforge.models.domain import CredibilityAssessment, Evidence


def calculate_claim_confidence(
    claim_id: str,
    evidence_pool: list[Evidence],
    assessments: list[CredibilityAssessment],
) -> float:
    score_by_evidence = {assessment.evidence_id: assessment.score for assessment in assessments}
    weighted_stance: dict[str, float] = defaultdict(float)
    total_weight = 0.0
    for evidence in evidence_pool:
        if evidence.claim_id != claim_id:
            continue
        weight = score_by_evidence.get(evidence.id, 0.35) * evidence.directness * evidence.relevance
        weighted_stance[evidence.stance] += weight
        total_weight += weight
    if total_weight == 0:
        return 0.15
    strongest = max(weighted_stance.values(), default=0.0)
    balance_penalty = min(weighted_stance["support"], weighted_stance["against"]) / total_weight
    return round(max(0.05, min(0.95, strongest / total_weight - 0.15 * balance_penalty)), 2)
