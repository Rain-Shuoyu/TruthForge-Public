import hashlib
from pathlib import Path

import pytest

from truthforge.models.domain import EvidenceAdmission, Source, ToolItem
from truthforge.services.evidence_registry import EvidenceRegistry
from truthforge.services.live_snapshot_store import LiveSnapshotStore
from truthforge.services.source_manifest import SourceManifest, load_source_manifest
from truthforge.tools.rag import RagTool

REPOSITORY_ROOT = Path(__file__).parents[2]


def admitted_item(
    source: Source,
    quote: str,
    *,
    claim_id: str = "C1",
    stage: str = "web_body",
) -> ToolItem:
    return ToolItem(
        source=source,
        quote=quote,
        stance="neutral",
        semantic_admission=EvidenceAdmission(
            claim_id=claim_id,
            source_id=source.id,
            content_hash=f"sha256:{hashlib.sha256(quote.encode()).hexdigest()}",
            stage=stage,
            decision="direct_evidence",
            relevance=0.8,
            directness=0.8,
            reason="Directly covers the claim.",
        ),
    )


def test_extracted_live_body_registers_as_valid_evidence(tmp_path):
    source = LiveSnapshotStore(tmp_path).persist(
        Source(
            id="web_example",
            title="Example",
            locator="https://example.test/evidence",
            provider="tavily",
        ),
        "Extracted source body",
    )
    registry = EvidenceRegistry(SourceManifest(tmp_path, {}))

    registered_source, evidence = registry.register(
        "C1",
        admitted_item(source, "Extracted source body"),
        tool_call_id="T1",
        extraction_method="text_extract",
    )

    assert registered_source.snapshot_status == "stored"
    assert evidence.status == "valid"


def test_registry_rejects_text_extract_quote_that_differs_from_snapshot(tmp_path):
    store = LiveSnapshotStore(tmp_path)
    source = store.persist(
        Source(id="web_example", title="Example", locator="https://example.test/evidence"),
        "Persisted source body",
    )
    registry = EvidenceRegistry(SourceManifest(tmp_path, {}))

    with pytest.raises(ValueError, match="match its stored snapshot"):
        registry.register(
            "C1",
            admitted_item(source, "Different quote"),
            tool_call_id="T1",
            extraction_method="text_extract",
        )
def test_registry_rejects_rag_evidence_without_verified_manifest_chunk(tmp_path):
    registry = EvidenceRegistry(SourceManifest(tmp_path, {}))
    item = ToolItem(
        source=Source(id="S1", title="Irrelevant", locator="https://example.test"),
        quote="Unrelated material",
        stance="neutral",
    )

    with pytest.raises(ValueError, match="verified manifest snapshot chunk"):
        registry.register("C1", item, tool_call_id="T1", extraction_method="rag")


def test_registry_rejects_web_snippets_even_with_direct_semantic_admission(tmp_path):
    registry = EvidenceRegistry(SourceManifest(tmp_path, {}))
    source = Source(id="S1", title="Candidate", locator="https://example.test")

    with pytest.raises(ValueError, match="must be extracted"):
        registry.register(
            "C1",
            admitted_item(source, "Search result snippet", stage="web_candidate"),
            tool_call_id="T1",
            extraction_method="web_search",
        )


    registry = EvidenceRegistry(SourceManifest(tmp_path, {}))
    source = Source(id="S1", title="Irrelevant", locator="https://example.test")
    item = admitted_item(source, "Unrelated material", stage="rag_chunk").model_copy(
        update={
            "semantic_admission": EvidenceAdmission(
                claim_id="C1",
                source_id="S1",
                content_hash=f"sha256:{hashlib.sha256(b'Unrelated material').hexdigest()}",
                stage="rag_chunk",
                decision="background_only",
                relevance=0.2,
                directness=0.2,
                reason="Only broad background material.",
            )
        }
    )

    with pytest.raises(ValueError, match="verified manifest snapshot chunk"):
        registry.register("C1", item, tool_call_id="T1", extraction_method="rag")

    wrong_hash = admitted_item(source, "Unrelated material", stage="rag_chunk").model_copy(
        update={
            "semantic_admission": admitted_item(
                source, "Other material", stage="rag_chunk"
            ).semantic_admission
        }
    )
    with pytest.raises(ValueError, match="verified manifest snapshot chunk"):
        registry.register("C1", wrong_hash, tool_call_id="T1", extraction_method="rag")


def test_registry_rebinds_admission_after_verified_manifest_url_match(tmp_path):
    manifest = load_source_manifest(REPOSITORY_ROOT)
    entry = manifest.entries["S_APPLE_CHARGE"]
    quote = (REPOSITORY_ROOT / entry.snapshot_path).read_text(encoding="utf-8")
    source = LiveSnapshotStore(tmp_path).persist(
        Source(
            id="web_apple_charge",
            title="Live Apple result",
            locator=entry.url,
            provider="tavily",
        ),
        quote,
    )

    registered_source, evidence = EvidenceRegistry(manifest).register(
        "C1",
        admitted_item(source, quote),
        tool_call_id="T1",
        extraction_method="text_extract",
    )

    assert registered_source.id == "S_APPLE_CHARGE"
    assert evidence.source_id == "S_APPLE_CHARGE"
    assert evidence.semantic_admission is not None
    assert evidence.semantic_admission.source_id == "S_APPLE_CHARGE"


def test_registry_keeps_changed_live_body_at_manifest_url_as_runtime_source(tmp_path):
    manifest = load_source_manifest(REPOSITORY_ROOT)
    entry = manifest.entries["S_APPLE_CHARGE"]
    quote = "A newer live page body that differs from the curated snapshot."
    source = LiveSnapshotStore(tmp_path).persist(
        Source(
            id="web_apple_charge_new",
            title="Live Apple result",
            locator=entry.url,
            provider="tavily",
        ),
        quote,
    )

    registered_source, evidence = EvidenceRegistry(manifest).register(
        "C1",
        admitted_item(source, quote),
        tool_call_id="T1",
        extraction_method="text_extract",
    )

    assert registered_source.id == "web_apple_charge_new"
    assert registered_source.snapshot_path == (
        "data/runtime/live_snapshots/"
        f"{registered_source.content_hash.removeprefix('sha256:')}.md"
    )
    assert evidence.source_id == "web_apple_charge_new"
    assert evidence.semantic_admission is not None
    assert evidence.semantic_admission.source_id == "web_apple_charge_new"
    manifest = load_source_manifest(REPOSITORY_ROOT)
    source = Source(
        id="S_E02_REPOST",
        title="Untrusted title",
        locator="fixture://old-news/repost-2025",
    )
    entry = manifest.entries["S_E02_REPOST"]
    raw_snapshot = (REPOSITORY_ROOT / entry.snapshot_path).read_text(encoding="utf-8")
    quote = RagTool._chunks(RagTool._retrievable_text(raw_snapshot))[0]
    chunk_id = "S_E02_REPOST_CHUNK_001"

    registered_source, evidence = EvidenceRegistry(manifest).register(
        "C_TIME_01",
        admitted_item(source, quote, claim_id="C_TIME_01", stage="rag_chunk").model_copy(
            update={"stance": "against", "chunk_id": chunk_id}
        ),
        tool_call_id="T1",
        extraction_method="rag",
    )

    assert registered_source.canonical_source_id == "S_E02_ORIGINAL_NEWS"
    assert registered_source.independence_group == "S_E02_ORIGINAL_NEWS"
    assert evidence.independence_group == "S_E02_ORIGINAL_NEWS"
    assert evidence.temporal_observation_ids == [
        "S_E02_REPOST_time_01",
        "S_E02_REPOST_time_02",
    ]
    assert evidence.status == "valid"
