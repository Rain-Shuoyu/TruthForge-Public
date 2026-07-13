from pathlib import Path

from truthforge.services.source_manifest import load_source_manifest

REPOSITORY_ROOT = Path(__file__).parents[2]


def test_old_news_manifest_declares_canonical_repost_provenance():
    manifest = load_source_manifest(REPOSITORY_ROOT)
    original = manifest.entries["S_E02_ORIGINAL_NEWS"]
    repost = manifest.entries["S_E02_REPOST"]

    assert original.canonical_source_id == original.source_id
    assert repost.canonical_source_id == original.source_id
    assert repost.relationships[0].relation == "repost"
    assert repost.relationships[0].related_source_id == original.source_id
    assert [(item.role, item.raw_value) for item in repost.temporal_observations] == [
        ("event", "2023-06-01"),
        ("repost", "2025-07-01"),
    ]
    assert manifest.verify() == []


def test_manifest_rejects_unknown_canonical_source(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "source_manifest.yaml").write_text(
        """sources:
  - source_id: S1
    title: Example
    organization: Example Org
    url: https://example.test/source
    source_type: unknown
    access_status: not_checked
    snapshot_status: missing
    provenance:
      canonical_source_id: MISSING
""",
        encoding="utf-8",
    )

    manifest = load_source_manifest(tmp_path)

    assert manifest.verify() == ["S1: canonical source is unknown"]


def test_manifest_rejects_canonical_cycle(tmp_path):
    (tmp_path / "data").mkdir()
    (tmp_path / "data" / "source_manifest.yaml").write_text(
        """sources:
  - source_id: S1
    title: One
    organization: Example Org
    url: https://example.test/one
    source_type: unknown
    access_status: not_checked
    snapshot_status: missing
    provenance:
      canonical_source_id: S2
  - source_id: S2
    title: Two
    organization: Example Org
    url: https://example.test/two
    source_type: unknown
    access_status: not_checked
    snapshot_status: missing
    provenance:
      canonical_source_id: S1
""",
        encoding="utf-8",
    )

    manifest = load_source_manifest(tmp_path)

    assert manifest.verify() == [
        "S1: canonical source relationship contains a cycle",
        "S2: canonical source relationship contains a cycle",
    ]
