from truthforge.models.domain import Source, ToolItem
from truthforge.services.evidence_registry import EvidenceRegistry
from truthforge.services.live_snapshot_store import LiveSnapshotStore
from truthforge.services.source_manifest import SourceManifest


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
