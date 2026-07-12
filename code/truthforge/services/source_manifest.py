"""Source-manifest loading and hash validation."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from pathlib import Path

import yaml


@dataclass(frozen=True)
class ManifestSource:
    source_id: str
    title: str
    organization: str
    url: str
    source_type: str
    published_at: str | None
    access_status: str
    snapshot_status: str
    snapshot_path: str | None
    content_hash: str | None
    applicable_claim_ids: list[str]
    fact_ids: list[str]

    @property
    def is_valid_snapshot(self) -> bool:
        return (
            self.access_status == "available"
            and self.snapshot_status == "stored"
            and self.snapshot_path is not None
            and self.content_hash is not None
        )


class SourceManifest:
    def __init__(self, code_root: Path, entries: dict[str, ManifestSource]) -> None:
        self.code_root = code_root
        self.entries = entries

    def valid_entries(self) -> list[ManifestSource]:
        return [entry for entry in self.entries.values() if entry.is_valid_snapshot]

    def snapshot_file(self, entry: ManifestSource) -> Path:
        if entry.snapshot_path is None:
            raise ValueError(f"Source {entry.source_id} has no snapshot path")
        return self.code_root / entry.snapshot_path

    def verify(self) -> list[str]:
        errors: list[str] = []
        for entry in self.entries.values():
            if not entry.is_valid_snapshot:
                continue
            path = self.snapshot_file(entry)
            if not path.exists():
                errors.append(f"{entry.source_id}: snapshot is missing")
                continue
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            expected = entry.content_hash.removeprefix("sha256:") if entry.content_hash else ""
            if digest != expected:
                errors.append(f"{entry.source_id}: content hash mismatch")
        return errors


def load_source_manifest(code_root: Path) -> SourceManifest:
    path = code_root / "data" / "source_manifest.yaml"
    content = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    entries = {
        item["source_id"]: ManifestSource(
            source_id=item["source_id"],
            title=item["title"],
            organization=item["organization"],
            url=item["url"],
            source_type=item["source_type"],
            published_at=item.get("published_at"),
            access_status=item["access_status"],
            snapshot_status=item["snapshot_status"],
            snapshot_path=item.get("snapshot_path"),
            content_hash=item.get("content_hash"),
            applicable_claim_ids=item.get("applicable_claim_ids", []),
            fact_ids=item.get("fact_ids", []),
        )
        for item in content.get("sources", [])
    }
    return SourceManifest(code_root, entries)
