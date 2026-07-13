from pathlib import Path

from truthforge.models.domain import Source, ToolItem
from truthforge.services.evidence_registry import EvidenceRegistry
from truthforge.services.live_snapshot_store import LiveSnapshotStore
from truthforge.services.source_manifest import SourceManifest, load_source_manifest

REPOSITORY_ROOT = Path(__file__).parents[2]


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
        ToolItem(source=source, quote="Extracted source body", stance="neutral"),
        tool_call_id="T1",
        extraction_method="text_extract",
    )

    assert registered_source.snapshot_status == "stored"
    assert evidence.status == "valid"


def test_manifest_repost_registration_uses_canonical_independence_group():
    manifest = load_source_manifest(REPOSITORY_ROOT)
    source = Source(
        id="S_E02_REPOST",
        title="Untrusted title",
        locator="fixture://old-news/repost-2025",
    )

    registered_source, evidence = EvidenceRegistry(manifest).register(
        "C_TIME_01",
        ToolItem(source=source, quote="转载材料", stance="against"),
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
