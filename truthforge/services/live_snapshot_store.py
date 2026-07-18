"""Persist extracted live-source text as hash-addressed runtime snapshots."""

from __future__ import annotations

import hashlib
import re
from datetime import date
from pathlib import Path

from truthforge.models.domain import Source

_LABELED_NUMERIC_DATE_PATTERN = re.compile(
    r"^\s*(?:published|updated|last\s+updated|last\s+revised|revised|"
    r"发布日期?|发布于|更新日期?|更新于|修订日期?|修订于)\s*(?:on\s*)?[:：]?\s*"
    r"(20\d{2})[-/.年](\d{1,2})[-/.月](\d{1,2})(?:日)?",
    re.IGNORECASE | re.MULTILINE,
)
_NAMED_DATE_PATTERN = re.compile(
    r"^\s*(?:published|updated|last\s+updated|last\s+revised|revised)\s*(?:on|:)?\s*"
    r"([A-Za-z]+)\s+(\d{1,2}),\s*(20\d{2})",
    re.IGNORECASE | re.MULTILINE,
)


def normalize_snapshot_text(text: str) -> str:
    return text.strip() + "\n"


def text_content_hash(text: str) -> str:
    normalized = normalize_snapshot_text(text)
    return f"sha256:{hashlib.sha256(normalized.encode('utf-8')).hexdigest()}"


def infer_published_at(text: str) -> str | None:
    numeric = _LABELED_NUMERIC_DATE_PATTERN.search(text[:2000])
    if numeric is not None:
        try:
            return date(
                int(numeric.group(1)), int(numeric.group(2)), int(numeric.group(3))
            ).isoformat()
        except ValueError:
            return None
    named = _NAMED_DATE_PATTERN.search(text[:2000])
    if named is None:
        return None
    try:
        month = {
            "january": 1,
            "february": 2,
            "march": 3,
            "april": 4,
            "may": 5,
            "june": 6,
            "july": 7,
            "august": 8,
            "september": 9,
            "october": 10,
            "november": 11,
            "december": 12,
        }[named.group(1).lower()]
        return f"{int(named.group(3)):04d}-{month:02d}-{int(named.group(2)):02d}"
    except (KeyError, ValueError):
        return None


class LiveSnapshotStore:
    def __init__(self, code_root: Path) -> None:
        self.code_root = code_root
        self.snapshot_dir = code_root / "data" / "runtime" / "live_snapshots"

    def hydrate(self, source: Source, text: str) -> Source:
        return source.model_copy(
            update={"published_at": source.published_at or infer_published_at(text)}
        )

    def persist(self, source: Source, text: str) -> Source:
        normalized = normalize_snapshot_text(text)
        content_hash = text_content_hash(normalized)
        self.snapshot_dir.mkdir(parents=True, exist_ok=True)
        filename = f"{content_hash.removeprefix('sha256:')}.md"
        path = self.snapshot_dir / filename
        if not path.exists():
            path.write_text(normalized, encoding="utf-8")
        hydrated = self.hydrate(source, normalized)
        return hydrated.model_copy(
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
        return source.content_hash == text_content_hash(path.read_text(encoding="utf-8"))
