from truthforge.models.domain import Evidence, KeyConclusion, Source, Verdict
from truthforge.services.citation_guard import CitationGuard
from truthforge.services.report_formatter import ReportFormatter


def source(source_id="S001", *, snapshot_status="stored"):
    return Source(
        id=source_id,
        title="Verified source",
        locator="https://example.test/source",
        source_type="government",
        publisher="Test authority",
        snapshot_status=snapshot_status,
    )


def evidence(
    evidence_id="E001",
    *,
    claim_id="C1",
    source_id="S001",
    status="valid",
):
    return Evidence(
        id=evidence_id,
        claim_id=claim_id,
        source_id=source_id,
        quote="Verified source content.",
        stance="against",
        extraction_method="rag",
        status=status,
    )


def conclusion(evidence_ids, *, support_status="supported", claim_id="C1"):
    return KeyConclusion(
        conclusion_id="K001",
        claim_id=claim_id,
        text="A supported conclusion.",
        evidence_ids=evidence_ids,
        support_status=support_status,
    )


def test_guard_rejects_unknown_evidence_id():
    result = CitationGuard().validate([conclusion(["E999"])], [], {})
    assert result.passed is False
    assert result.issues[0].code == "unknown_evidence"


def test_guard_rejects_claim_mismatch_and_missing_source():
    item = evidence(claim_id="C2")
    result = CitationGuard().validate([conclusion([item.id])], [item], {})
    assert {issue.code for issue in result.issues} == {"unknown_source", "unsupported_conclusion"}

    result = CitationGuard().validate([conclusion([item.id])], [item], {"S001": source()})
    assert {issue.code for issue in result.issues} == {"claim_mismatch", "unsupported_conclusion"}


def test_guard_allows_insufficient_evidence_without_citation():
    result = CitationGuard().validate(
        [conclusion([], support_status="insufficient_evidence")], [], {}
    )
    assert result.passed is True


def test_guard_rejects_snippet_only_and_missing_snapshot():
    item = evidence(status="snippet_only")
    result = CitationGuard().validate([conclusion([item.id])], [item], {"S001": source()})
    assert "snippet_only" in {issue.code for issue in result.issues}

    item = evidence()
    result = CitationGuard().validate(
        [conclusion([item.id])], [item], {"S001": source(snapshot_status="missing")}
    )
    assert "missing_snapshot" in {issue.code for issue in result.issues}


def test_guard_rejects_decisive_verdict_without_remaining_evidence():
    result = CitationGuard().validate(
        [conclusion([], support_status="insufficient_evidence")],
        [],
        {},
        required_evidence_claim_ids={"C1"},
    )

    assert result.passed is False
    assert result.downgraded_claim_ids == ["C1"]
    assert result.issues[0].code == "unsupported_conclusion"


def test_formatter_reuses_source_number_for_multiple_evidence():
    first = evidence("E001")
    second = evidence("E002")
    markdown = ReportFormatter().format(
        verdict=Verdict(label="基本不实", confidence=0.8, reasoning_summary="test"),
        conclusions=[conclusion([first.id, second.id])],
        evidence_pool=[first, second],
        sources={"S001": source()},
        conflicts=[],
        reviews=[],
    )
    assert "[1][1]" not in markdown
    assert markdown.count("[1] Test authority") == 1
