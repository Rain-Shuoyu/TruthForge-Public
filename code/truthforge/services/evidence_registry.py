"""Stable per-run source and evidence registration."""

from __future__ import annotations

import hashlib

from truthforge.models.domain import Evidence, Source, ToolItem
from truthforge.services.source_manifest import SourceManifest


class EvidenceRegistry:
    def __init__(self, manifest: SourceManifest) -> None:
        self.manifest = manifest

    def register(
        self,
        claim_id: str,
        item: ToolItem,
        *,
        tool_call_id: str,
        extraction_method: str,
        cache_hit: bool = False,
    ) -> tuple[Source, Evidence]:
        manifest_source = self.manifest.entries.get(item.source.id) or next(
            (entry for entry in self.manifest.entries.values() if entry.url == item.source.locator),
            None,
        )
        source = item.source.model_copy(
            update={
                "id": manifest_source.source_id if manifest_source else item.source.id,
                "title": manifest_source.title if manifest_source else item.source.title,
                "locator": manifest_source.url if manifest_source else item.source.locator,
                "source_type": manifest_source.source_type
                if manifest_source
                else item.source.source_type,
                "publisher": manifest_source.organization
                if manifest_source
                else item.source.publisher,
                "published_at": manifest_source.published_at
                if manifest_source
                else item.source.published_at,
                "content_hash": manifest_source.content_hash
                if manifest_source
                else item.source.content_hash,
                "snapshot_path": manifest_source.snapshot_path
                if manifest_source
                else item.source.snapshot_path,
                "access_status": manifest_source.access_status
                if manifest_source
                else item.source.access_status,
                "snapshot_status": manifest_source.snapshot_status
                if manifest_source
                else item.source.snapshot_status,
                "fact_ids": manifest_source.fact_ids if manifest_source else item.source.fact_ids,
            }
        )
        content_hash = f"sha256:{hashlib.sha256(item.quote.encode('utf-8')).hexdigest()}"
        status = (
            "valid"
            if source.snapshot_status == "stored"
            and extraction_method in {"rag", "text_extract"}
            else "snippet_only"
        )
        evidence = Evidence(
            id=self._evidence_id(claim_id, source.id, content_hash),
            claim_id=claim_id,
            source_id=source.id,
            quote=item.quote,
            stance=item.stance,
            directness=item.directness,
            date=source.published_at,
            extraction_method=extraction_method,
            relevance=item.relevance,
            status=status,
            tool_call_id=tool_call_id,
            chunk_id=self._chunk_id(source.id, content_hash),
            content_hash=content_hash,
            fact_ids=source.fact_ids,
            independence_group=source.independence_group or source.id,
        )
        return source, evidence

    @staticmethod
    def _evidence_id(claim_id: str, source_id: str, content_hash: str) -> str:
        digest = hashlib.sha256(f"{claim_id}:{source_id}:{content_hash}".encode()).hexdigest()[:10]
        return f"E_{digest}"

    @staticmethod
    def _chunk_id(source_id: str, content_hash: str) -> str:
        return f"{source_id}_{content_hash.removeprefix('sha256:')[:10]}"
