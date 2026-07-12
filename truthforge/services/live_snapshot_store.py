"""Persist extracted live-source text as hash-addressed runtime snapshots."""

from __future__ import annotations

import hashlib
from pathlib import Path

from truthforge.models.domain import Source


class LiveSnapshotStore:
    def __init__(self, code_root: Path) -> None:
        self.code_root = code_root
        self.snapshot_dir = code_root / "data" / "runtime" / "live_snapshots"

    def persist(self, source: Source, text: str) -> Source:
        normalized = text.strip() + "\n"
        content_hash = f"sha256:{hashlib.sha256(normalized.encode('utf-8')).hexdigest()}"
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        path = self.snapshot_dir / f"{source.id}.md"
        path.write_text(normalized, encoding="utf-8")
        return source.model_copy(
            update={
                "content_hash": content_hash,
                "snapshot_path": str(path.relative_to(self.code_root)),
                "access_status": "available",
                "snapshot_status": "stored",
            }
        )

    def read(self, source: Source) -> str | None:
        if not self.matches(source):
            return None
        return (self.code_root / source.snapshot_path).read_text(encoding="utf-8")

    def matches(self, source: Source) -> bool:
        if not source.snapshot_path or not source.content_hash:
            return False
        path = self.code_root / source.snapshot_path
        if not path.is_file() or self.snapshot_dir not in path.parents:
            return False
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        return source.content_hash == f"sha256:{digest}"
