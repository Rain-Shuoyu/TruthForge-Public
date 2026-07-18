from truthforge.models.domain import CredibilityAssessment, Evidence
from truthforge.services.confidence import calculate_claim_confidence


def assessment(evidence_id, score=0.9):
    return CredibilityAssessment(
        evidence_id=evidence_id,
        source_id="S1",
        score=score,
        level="high",
        reason="test",
    )


def evidence(evidence_id, *, stance, group, directness=0.8, relevance=0.8):
    return Evidence(
        id=evidence_id,
        claim_id="C1",
        source_id=f"S_{evidence_id}",
        quote=f"Evidence {evidence_id}",
        stance=stance,
        extraction_method="test",
        independence_group=group,
        directness=directness,
        relevance=relevance,
    )


def test_neutral_evidence_does_not_raise_claim_confidence():
    item = evidence("E1", stance="neutral", group="G1")

    assert calculate_claim_confidence("C1", [item], [assessment(item.id)]) == 0.15


def test_neutral_fallback_stance_allows_cited_decisive_verdict_confidence():
    item = evidence("E1", stance="neutral", group="G1")

    assert (
        calculate_claim_confidence(
            "C1", [item], [assessment(item.id)], neutral_fallback_stance="against"
        )
        > 0.15
    )


def test_neutral_fallback_does_not_override_explicit_evidence_stance():
    against = evidence("E1", stance="against", group="G1")
    neutral = evidence("E2", stance="neutral", group="G2")

    baseline = calculate_claim_confidence(
        "C1", [against, neutral], [assessment("E1"), assessment("E2")]
    )
    fallback = calculate_claim_confidence(
        "C1",
        [against, neutral],
        [assessment("E1"), assessment("E2")],
        neutral_fallback_stance="support",
    )

    assert fallback == baseline


def test_decisive_evidence_contributes_confidence():
    item = evidence("E1", stance="against", group="G1")

    assert calculate_claim_confidence("C1", [item], [assessment(item.id)]) > 0.15


def test_same_independence_group_does_not_double_count_evidence():
    strongest = evidence("E1", stance="against", group="publisher.example")
    weaker_duplicate = evidence(
        "E2", stance="against", group="publisher.example", directness=0.4, relevance=0.4
    )

    alone = calculate_claim_confidence("C1", [strongest], [assessment("E1")])
    duplicated = calculate_claim_confidence(
        "C1", [strongest, weaker_duplicate], [assessment("E1"), assessment("E2")]
    )

    assert duplicated == alone


def test_canonical_source_group_does_not_double_count_repost_evidence():
    original = evidence("E1", stance="against", group="S_ORIGINAL")
    repost = evidence("E2", stance="against", group="S_ORIGINAL", directness=0.4, relevance=0.4)

    alone = calculate_claim_confidence("C1", [original], [assessment("E1")])
    grouped = calculate_claim_confidence(
        "C1", [original, repost], [assessment("E1"), assessment("E2")]
    )

    assert grouped == alone


def test_independent_groups_increase_confidence():
    first = evidence("E1", stance="against", group="publisher-a.example")
    second = evidence("E2", stance="against", group="publisher-b.example")

    single = calculate_claim_confidence("C1", [first], [assessment("E1")])
    independent = calculate_claim_confidence(
        "C1", [first, second], [assessment("E1"), assessment("E2")]
    )

    assert independent >= single


def test_independent_opposing_stance_keeps_conflict_penalty():
    against = evidence("E1", stance="against", group="publisher-a.example")
    support = evidence("E2", stance="support", group="publisher-b.example")

    uncontested = calculate_claim_confidence("C1", [against], [assessment("E1")])
    conflicted = calculate_claim_confidence(
        "C1", [against, support], [assessment("E1"), assessment("E2")]
    )

    assert conflicted < uncontested
