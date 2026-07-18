from truthforge.models.domain import Source
from truthforge.services.live_snapshot_store import LiveSnapshotStore, text_content_hash


def _source() -> Source:
    return Source(
        id="web_example",
        title="Example",
        locator="https://example.test/evidence",
        provider="tavily",
    )


def test_persisted_live_snapshot_is_hash_addressed_and_matches(tmp_path):
    store = LiveSnapshotStore(tmp_path)

    persisted = store.persist(_source(), "Extracted evidence")

    assert persisted.snapshot_status == "stored"
    assert persisted.snapshot_path == (
        f"data/runtime/live_snapshots/{text_content_hash('Extracted evidence').removeprefix('sha256:')}.md"
    )
    assert store.matches(persisted) is True


def test_snapshot_history_is_immutable_when_source_body_changes(tmp_path):
    store = LiveSnapshotStore(tmp_path)
    original = store.persist(_source(), "Original extracted evidence")
    updated = store.persist(_source(), "Updated extracted evidence")

    assert original.snapshot_path != updated.snapshot_path
    assert store.read(original) == "Original extracted evidence\n"
    assert store.read(updated) == "Updated extracted evidence\n"
    assert store.matches(original) is True
    assert store.matches(updated) is True


def test_persisting_identical_content_is_idempotent(tmp_path):
    store = LiveSnapshotStore(tmp_path)

    first = store.persist(_source(), "Extracted evidence")
    second = store.persist(_source(), "Extracted evidence")

    assert first.snapshot_path == second.snapshot_path
    assert first.content_hash == second.content_hash


def test_hydrate_accepts_explicit_labeled_dates_only(tmp_path):
    store = LiveSnapshotStore(tmp_path)

    numeric = store.hydrate(_source(), "发布日期：2025-03-04\n正文")
    named = store.hydrate(_source(), "Last Revised: June 25, 2026\nBody")
    preserved = store.hydrate(
        _source().model_copy(update={"published_at": "2024-01-02"}),
        "发布日期：2025-03-04\nBody",
    )
    unlabelled = store.hydrate(_source(), "研究始于 2025-03-04，结论见参考文献。")

    assert numeric.published_at == "2025-03-04"
    assert named.published_at == "2026-06-25"
    assert preserved.published_at == "2024-01-02"
    assert unlabelled.published_at is None


def test_hydrate_rejects_invalid_labeled_date(tmp_path):
    store = LiveSnapshotStore(tmp_path)

    hydrated = store.hydrate(_source(), "发布日期：2025-02-30\nBody")

    assert hydrated.published_at is None


def test_snapshot_hash_check_detects_tampering(tmp_path):
    store = LiveSnapshotStore(tmp_path)
    source = store.persist(_source(), "Extracted evidence")
    (tmp_path / source.snapshot_path).write_text("tampered", encoding="utf-8")

    assert store.matches(source) is False
