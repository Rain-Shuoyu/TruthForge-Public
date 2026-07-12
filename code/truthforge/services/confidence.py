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
    strongest_by_group: dict[tuple[str, str], float] = {}
    neutral_weight = 0.0
    for evidence in evidence_pool:
        if evidence.claim_id != claim_id:
            continue
        weight = score_by_evidence.get(evidence.id, 0.35) * evidence.directness * evidence.relevance
        if evidence.stance == "neutral":
            neutral_weight += weight
            continue
        group = evidence.independence_group or evidence.source_id
        key = (evidence.stance, group)
        strongest_by_group[key] = max(strongest_by_group.get(key, 0.0), weight)
    weighted_stance: dict[str, float] = defaultdict(float)
    for (stance, _group), weight in strongest_by_group.items():
        weighted_stance[stance] += weight
    total_weight = neutral_weight + sum(strongest_by_group.values())
    if total_weight == 0:
        return 0.15
    decisive_weight = weighted_stance["support"] + weighted_stance["against"]
    if decisive_weight == 0:
        return 0.15
    strongest = max(weighted_stance["support"], weighted_stance["against"])
    balance_penalty = min(weighted_stance["support"], weighted_stance["against"]) / decisive_weight
    coverage = decisive_weight / total_weight
    return round(
        max(0.05, min(0.95, coverage * (strongest / decisive_weight - 0.15 * balance_penalty))),
        2,
    )
