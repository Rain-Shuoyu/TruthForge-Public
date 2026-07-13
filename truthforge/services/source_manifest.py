"""Source-manifest loading and hash/provenance validation."""

from __future__ import annotations

import calendar
import hashlib
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import yaml

from truthforge.models.domain import SourceRelationship, TemporalObservation

_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_MONTH = re.compile(r"^(\d{4})-(\d{2})$")
_YEAR = re.compile(r"^(\d{4})$")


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
    canonical_source_id: str | None
    relationships: list[SourceRelationship]
    temporal_observations: list[TemporalObservation]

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
            if entry.is_valid_snapshot:
                path = self.snapshot_file(entry)
                if not path.exists():
                    errors.append(f"{entry.source_id}: snapshot is missing")
                else:
                    digest = hashlib.sha256(path.read_bytes()).hexdigest()
                    expected = entry.content_hash.removeprefix("sha256:") if entry.content_hash else ""
                    if digest != expected:
                        errors.append(f"{entry.source_id}: content hash mismatch")
            errors.extend(self._verify_provenance(entry))
        errors.extend(self._verify_canonical_cycles())
        errors.extend(self._verify_relationship_cycles())
        return errors

    def _verify_provenance(self, entry: ManifestSource) -> list[str]:
        errors: list[str] = []
        if entry.canonical_source_id and entry.canonical_source_id not in self.entries:
            errors.append(f"{entry.source_id}: canonical source is unknown")
        for relationship in entry.relationships:
            if relationship.source_id != entry.source_id:
                errors.append(f"{entry.source_id}: relationship source does not match manifest source")
            if relationship.relation != "original" and not (
                relationship.related_source_id or relationship.related_locator
            ):
                errors.append(f"{entry.source_id}: {relationship.relation} relationship has no target")
            if (
                relationship.related_source_id
                and relationship.related_source_id not in self.entries
            ):
                errors.append(
                    f"{entry.source_id}: relationship target {relationship.related_source_id} is unknown"
                )
        for observation in entry.temporal_observations:
            if observation.source_id != entry.source_id:
                errors.append(f"{entry.source_id}: temporal observation source does not match manifest source")
            if (observation.normalized_start is None) != (observation.normalized_end is None):
                errors.append(f"{entry.source_id}: temporal observation has incomplete date interval")
            if (
                observation.normalized_start
                and observation.normalized_end
                and observation.normalized_start > observation.normalized_end
            ):
                errors.append(f"{entry.source_id}: temporal observation has reversed date interval")
            if observation.precision != "unknown" and observation.normalized_start is None:
                errors.append(f"{entry.source_id}: temporal observation has invalid {observation.precision} date")
        return errors

    def _verify_canonical_cycles(self) -> list[str]:
        errors: list[str] = []
        for source_id in self.entries:
            visited: set[str] = set()
            current = source_id
            while True:
                canonical = self.entries[current].canonical_source_id
                if canonical is None or canonical == current:
                    break
                if canonical not in self.entries:
                    break
                if canonical in visited:
                    errors.append(f"{source_id}: canonical source relationship contains a cycle")
                    break
                visited.add(current)
                current = canonical
        return errors

    def _verify_relationship_cycles(self) -> list[str]:
        errors: list[str] = []
        for source_id in self.entries:
            visited: set[str] = set()
            current = source_id
            while True:
                target = next(
                    (
                        relationship.related_source_id
                        for relationship in self.entries[current].relationships
                        if relationship.status == "confirmed"
                        and relationship.relation in {"repost", "syndication", "mirror"}
                        and relationship.related_source_id
                    ),
                    None,
                )
                if target is None or target not in self.entries:
                    break
                if target in visited:
                    errors.append(f"{source_id}: source relationship contains a cycle")
                    break
                visited.add(current)
                current = target
        return errors


def _date_interval(raw_value: str) -> tuple[date | None, date | None, str]:
    try:
        if _DAY.fullmatch(raw_value):
            value = date.fromisoformat(raw_value)
            return value, value, "day"
        if match := _MONTH.fullmatch(raw_value):
            year, month = (int(value) for value in match.groups())
            return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1]), "month"
        if match := _YEAR.fullmatch(raw_value):
            year = int(match.group(1))
            return date(year, 1, 1), date(year, 12, 31), "year"
    except ValueError:
        return None, None, "unknown"
    return None, None, "unknown"


def _load_observation(source_id: str, index: int, raw: dict[str, object]) -> TemporalObservation:
    raw_value = str(raw.get("raw_value", raw.get("value", ""))).strip()
    normalized_start, normalized_end, inferred_precision = _date_interval(raw_value)
    precision = str(raw.get("precision", inferred_precision))
    if precision != inferred_precision:
        normalized_start = None
        normalized_end = None
    return TemporalObservation(
        id=str(raw.get("id", f"{source_id}_time_{index:02d}")),
        role=str(raw.get("role", "publication")),
        raw_value=raw_value,
        normalized_start=normalized_start,
        normalized_end=normalized_end,
        precision=precision,
        basis=str(raw.get("basis", "manifest_declared")),
        status=str(raw.get("status", "asserted")),
        source_id=source_id,
        evidence_id=str(raw["evidence_id"]) if raw.get("evidence_id") else None,
        excerpt=str(raw["excerpt"]) if raw.get("excerpt") else None,
    )


def _load_relationship(source_id: str, raw: dict[str, object]) -> SourceRelationship:
    return SourceRelationship(
        source_id=source_id,
        related_source_id=str(raw["related_source_id"]) if raw.get("related_source_id") else None,
        related_locator=str(raw["related_locator"]) if raw.get("related_locator") else None,
        relation=str(raw.get("relation", "unknown")),
        basis=str(raw.get("basis", "manifest_declared")),
        status=str(raw.get("status", "unresolved")),
    )


def _relationships(source_id: str, provenance: dict[str, object]) -> list[SourceRelationship]:
    raw_relationships = provenance.get("relationships")
    if raw_relationships is None and provenance.get("relationship") is not None:
        raw_relationships = [provenance["relationship"]]
    return [
        _load_relationship(source_id, raw)
        for raw in raw_relationships or []
        if isinstance(raw, dict)
    ]


def load_source_manifest(code_root: Path) -> SourceManifest:
    path = code_root / "data" / "source_manifest.yaml"
    content = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    entries: dict[str, ManifestSource] = {}
    for item in content.get("sources", []):
        source_id = item["source_id"]
        provenance = item.get("provenance", {}) or {}
        observations = item.get("temporal_observations", []) or []
        entries[source_id] = ManifestSource(
            source_id=source_id,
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
            canonical_source_id=provenance.get("canonical_source_id"),
            relationships=_relationships(source_id, provenance),
            temporal_observations=[
                _load_observation(source_id, index, raw)
                for index, raw in enumerate(observations, start=1)
                if isinstance(raw, dict)
            ],
        )
    return SourceManifest(code_root, entries)
