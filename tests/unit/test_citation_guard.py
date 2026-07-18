import hashlib
from pathlib import Path

from truthforge.models.domain import (
    Evidence,
    EvidenceAdmission,
    EvidenceExcerpt,
    KeyConclusion,
    Source,
    Verdict,
)
from truthforge.services.citation_guard import CitationGuard
from truthforge.services.live_snapshot_store import normalize_snapshot_text, text_content_hash
from truthforge.services.report_formatter import ReportFormatter
from truthforge.services.source_manifest import load_source_manifest
from truthforge.tools.rag import RagTool

REPOSITORY_ROOT = Path(__file__).parents[2]


def source(source_id="S001", *, snapshot_status="stored"):
    return Source(
        id=source_id,
        title="Verified source",
        locator="https://example.test/source",
        source_type="government",
        publisher="Test authority",
        snapshot_status=snapshot_status,
    )


def stored_source(tmp_path, body="Verified source content.", *, source_id="S001"):
    path = tmp_path / "data" / "source_snapshots" / f"{source_id}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(normalize_snapshot_text(body), encoding="utf-8")
    return source(source_id).model_copy(
        update={
            "snapshot_path": str(path.relative_to(tmp_path)),
            "content_hash": text_content_hash(body),
        }
    )


def evidence(
    evidence_id="E001",
    *,
    claim_id="C1",
    source_id="S001",
    quote="Verified source content.",
    extraction_method="text_extract",
    status="valid",
    chunk_id=None,
):
    content_hash = f"sha256:{hashlib.sha256(quote.encode()).hexdigest()}"
    return Evidence(
        id=evidence_id,
        claim_id=claim_id,
        source_id=source_id,
        quote=quote,
        stance="against",
        extraction_method=extraction_method,
        status=status,
        chunk_id=chunk_id,
        content_hash=content_hash,
        semantic_admission=EvidenceAdmission(
            claim_id=claim_id,
            source_id=source_id,
            content_hash=content_hash,
            stage="rag_chunk" if extraction_method == "rag" else "web_body",
            decision="direct_evidence",
            stance="against",
            relevance=0.8,
            directness=0.8,
            reason="Directly addresses the claim.",
            requirement_supports=[],
            covered_requirement_ids=[],
        ),
    )


def conclusion(evidence_ids, *, support_status="supported", claim_id="C1"):
    return KeyConclusion(
        conclusion_id="K001",
        claim_id=claim_id,
        text="A supported conclusion.",
        evidence_ids=evidence_ids,
        support_status=support_status,
    )


def test_guard_rejects_evidence_excerpt_outside_final_quote(tmp_path):
    item = evidence(quote="Verified source content with a direct finding.")
    result = CitationGuard(tmp_path).validate(
        [
            conclusion([item.id]).model_copy(
                update={
                    "evidence_excerpts": [
                        EvidenceExcerpt(evidence_id=item.id, text="Invented finding.")
                    ]
                }
            )
        ],
        [item],
        {"S001": stored_source(tmp_path, item.quote)},
    )

    assert "invalid_evidence_excerpt" in {issue.code for issue in result.issues}
    assert result.downgraded_claim_ids == ["C1"]


def test_guard_accepts_exact_evidence_excerpt(tmp_path):
    item = evidence(quote="Verified source content with a direct finding.")
    result = CitationGuard(tmp_path).validate(
        [
            conclusion([item.id]).model_copy(
                update={
                    "evidence_excerpts": [
                        EvidenceExcerpt(evidence_id=item.id, text="a direct finding.")
                    ]
                }
            )
        ],
        [item],
        {"S001": stored_source(tmp_path, item.quote)},
    )

    assert result.passed is True


    result = CitationGuard().validate([conclusion(["E999"])], [], {})

    assert result.passed is False
    assert result.issues[0].code == "unknown_evidence"


def test_guard_rejects_claim_mismatch_and_missing_source(tmp_path):
    item = evidence(claim_id="C2")
    result = CitationGuard(tmp_path).validate([conclusion([item.id])], [item], {})
    assert {issue.code for issue in result.issues} == {"unknown_source", "unsupported_conclusion"}

    result = CitationGuard(tmp_path).validate(
        [conclusion([item.id])], [item], {"S001": stored_source(tmp_path)}
    )
    assert {issue.code for issue in result.issues} == {"claim_mismatch", "unsupported_conclusion"}


def test_guard_allows_insufficient_evidence_without_citation():
    result = CitationGuard().validate(
        [conclusion([], support_status="insufficient_evidence")], [], {}
    )

    assert result.passed is True


def test_guard_rejects_snippet_only_and_missing_snapshot(tmp_path):
    item = evidence(status="snippet_only")
    result = CitationGuard(tmp_path).validate(
        [conclusion([item.id])], [item], {"S001": stored_source(tmp_path)}
    )
    assert "snippet_only" in {issue.code for issue in result.issues}

    item = evidence()
    result = CitationGuard(tmp_path).validate(
        [conclusion([item.id])], [item], {"S001": source(snapshot_status="missing")}
    )
    assert "missing_snapshot" in {issue.code for issue in result.issues}


def test_guard_allows_provenance_valid_evidence_without_optional_semantic_admission(tmp_path):
    item = evidence().model_copy(update={"semantic_admission": None})

    result = CitationGuard(tmp_path).validate(
        [conclusion([item.id])], [item], {"S001": stored_source(tmp_path)}
    )

    assert result.allowed_evidence_by_claim == {"C1": ["E001"]}
    assert result.passed is True


def test_guard_rejects_semantic_admission_with_mismatched_binding(tmp_path):
    item = evidence().model_copy(
        update={"semantic_admission": evidence(claim_id="C2").semantic_admission}
    )

    result = CitationGuard(tmp_path).validate(
        [conclusion([item.id])], [item], {"S001": stored_source(tmp_path)}
    )

    assert result.allowed_evidence_by_claim == {"C1": []}
    assert "semantic_admission_failed" in {issue.code for issue in result.issues}


def test_guard_rejects_semantic_admission_with_mismatched_stage(tmp_path):
    item = evidence().model_copy(
        update={"semantic_admission": evidence().semantic_admission.model_copy(update={"stage": "rag_chunk"})}
    )

    result = CitationGuard(tmp_path).validate(
        [conclusion([item.id])], [item], {"S001": stored_source(tmp_path)}
    )

    assert result.allowed_evidence_by_claim == {"C1": []}
    assert "semantic_admission_failed" in {issue.code for issue in result.issues}


def test_guard_requires_evidence_for_decisive_claim():
    result = CitationGuard().validate(
        [conclusion([], support_status="insufficient_evidence")],
        [],
        {},
        required_evidence_claim_ids={"C1"},
    )

    assert result.passed is False
    assert result.downgraded_claim_ids == ["C1"]
    assert result.issues[0].code == "unsupported_conclusion"


def test_guard_rejects_missing_or_duplicate_expected_conclusions():
    missing = CitationGuard().validate(
        [], [], {}, expected_claim_ids={"C1", "C2"}
    )
    assert {issue.claim_id for issue in missing.issues} == {"C1", "C2"}
    assert {issue.code for issue in missing.issues} == {"conclusion_cardinality_mismatch"}

    duplicated = CitationGuard().validate(
        [
            conclusion([], support_status="insufficient_evidence"),
            conclusion([], support_status="insufficient_evidence"),
        ],
        [],
        {},
        expected_claim_ids={"C1"},
    )
    assert "conclusion_cardinality_mismatch" in {issue.code for issue in duplicated.issues}


def test_guard_fails_closed_without_root_or_snapshot_metadata(tmp_path):
    item = evidence()
    persisted = stored_source(tmp_path)

    rootless = CitationGuard().validate([conclusion([item.id])], [item], {"S001": persisted})
    assert rootless.allowed_evidence_by_claim == {"C1": []}
    assert "snapshot_path_invalid" in {issue.code for issue in rootless.issues}

    missing_metadata = CitationGuard(tmp_path).validate(
        [conclusion([item.id])], [item], {"S001": source()}
    )
    assert "missing_snapshot" in {issue.code for issue in missing_metadata.issues}


def test_guard_rejects_snapshot_path_escape_and_hash_mismatch(tmp_path):
    outside = tmp_path.parent / "outside.md"
    outside.write_text("unexpected body", encoding="utf-8")
    item = evidence()
    escaped = source().model_copy(
        update={"snapshot_path": "../outside.md", "content_hash": text_content_hash("unexpected body")}
    )
    result = CitationGuard(tmp_path).validate([conclusion([item.id])], [item], {"S001": escaped})
    assert "snapshot_path_invalid" in {issue.code for issue in result.issues}

    bad_hash = stored_source(tmp_path).model_copy(update={"content_hash": "sha256:deadbeef"})
    result = CitationGuard(tmp_path).validate([conclusion([item.id])], [item], {"S001": bad_hash})
    assert "snapshot_hash_mismatch" in {issue.code for issue in result.issues}


def test_guard_rejects_evidence_hash_and_text_extract_body_mismatches(tmp_path):
    item = evidence().model_copy(update={"content_hash": "sha256:deadbeef"})
    result = CitationGuard(tmp_path).validate(
        [conclusion([item.id])], [item], {"S001": stored_source(tmp_path)}
    )
    assert "semantic_admission_failed" in {issue.code for issue in result.issues}

    item = evidence(quote="Different persisted body")
    result = CitationGuard(tmp_path).validate(
        [conclusion([item.id])], [item], {"S001": stored_source(tmp_path)}
    )
    assert "evidence_snapshot_content_mismatch" in {issue.code for issue in result.issues}


def test_guard_accepts_only_exact_manifest_rag_chunk():
    manifest = load_source_manifest(REPOSITORY_ROOT)
    entry = manifest.entries["S_APPLE_CHARGE"]
    chunks = RagTool._chunks(
        RagTool._retrievable_text((REPOSITORY_ROOT / entry.snapshot_path).read_text(encoding="utf-8"))
    )
    quote = chunks[0]
    source_item = Source(
        id=entry.source_id,
        title=entry.title,
        locator=entry.url,
        snapshot_status="stored",
        snapshot_path=entry.snapshot_path,
        content_hash=entry.content_hash,
    )
    item = evidence(
        source_id=entry.source_id,
        quote=quote,
        extraction_method="rag",
        chunk_id=f"{entry.source_id}_CHUNK_001",
    )

    result = CitationGuard(REPOSITORY_ROOT).validate(
        [conclusion([item.id])], [item], {entry.source_id: source_item}
    )
    assert result.passed is True

    forged = item.model_copy(update={"quote": "forged chunk"})
    forged = forged.model_copy(
        update={
            "content_hash": f"sha256:{hashlib.sha256(forged.quote.encode()).hexdigest()}",
            "semantic_admission": forged.semantic_admission.model_copy(
                update={"content_hash": f"sha256:{hashlib.sha256(forged.quote.encode()).hexdigest()}"}
            ),
        }
    )
    result = CitationGuard(REPOSITORY_ROOT).validate(
        [conclusion([forged.id])], [forged], {entry.source_id: source_item}
    )
    assert "rag_chunk_mismatch" in {issue.code for issue in result.issues}


def test_report_formatter_deduplicates_source_citations():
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


def test_report_formatter_explains_semantic_rejection_when_no_source_is_citable():
    markdown = ReportFormatter().format(
        verdict=Verdict(label="缺乏证据", confidence=0.15, reasoning_summary="test"),
        conclusions=[conclusion([], support_status="insufficient_evidence")],
        evidence_pool=[],
        sources={},
        conflicts=[],
        reviews=[],
        retrieval_outcomes={
            "C1": {
                "last_attempt": {
                    "action": "web_search",
                    "status": "ok",
                    "error_code": "no_semantic_match",
                    "no_semantic_match": True,
                    "admitted_evidence_ids": [],
                }
            }
        },
    )

    assert "候选来源未覆盖主张的核心关系或必要条件。" in markdown

    markdown = ReportFormatter().format(
        verdict=Verdict(label="缺乏证据", confidence=0.15, reasoning_summary="test"),
        conclusions=[conclusion([], support_status="insufficient_evidence")],
        evidence_pool=[],
        sources={},
        conflicts=[],
        reviews=[],
        retrieval_outcomes={
            "C1": {
                "last_attempt": {
                    "action": "web_search",
                    "status": "empty",
                    "error_code": "no_topical_match",
                    "no_topical_match": True,
                }
            }
        },
    )

    assert "未检索到覆盖核心主张主题的可验证证据。" in markdown
