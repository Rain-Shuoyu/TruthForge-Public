from truthforge.models.domain import Source
from truthforge.services.live_snapshot_store import LiveSnapshotStore


def test_persisted_live_snapshot_has_matching_hash(tmp_path):
    store = LiveSnapshotStore(tmp_path)
    source = Source(
        id="web_example",
        title="Example",
        locator="https://example.test/evidence",
        provider="tavily",
    )

    persisted = store.persist(source, "Extracted evidence")

    assert persisted.snapshot_status == "stored"
    assert persisted.snapshot_path == "data/runtime/live_snapshots/web_example.md"
    assert store.matches(persisted) is True


def test_snapshot_hash_mismatch_is_detected(tmp_path):
    store = LiveSnapshotStore(tmp_path)
    source = store.persist(
        Source(id="web_example", title="Example", locator="https://example.test/evidence"),
        "Extracted evidence",
    )
    (tmp_path / source.snapshot_path).write_text("tampered", encoding="utf-8")

    assert store.matches(source) is False
