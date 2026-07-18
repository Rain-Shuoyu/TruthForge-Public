"""Stable per-run source and evidence registration."""

from __future__ import annotations

import hashlib
import re

from truthforge.models.domain import Evidence, Source, ToolItem
from truthforge.services.live_snapshot_store import text_content_hash
from truthforge.services.source_manifest import SourceManifest
from truthforge.tools.rag import RagTool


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
        manifest_source = self.manifest.entries.get(item.source.id)
        if manifest_source is None and item.source.content_hash:
            manifest_source = next(
                (
                    entry
                    for entry in self.manifest.entries.values()
                    if entry.url == item.source.locator
                    and entry.content_hash == item.source.content_hash
                ),
                None,
            )
        source_id = manifest_source.source_id if manifest_source else item.source.id
        canonical_source_id = (
            manifest_source.canonical_source_id if manifest_source else item.source.canonical_source_id
        )
        content_hash = f"sha256:{hashlib.sha256(item.quote.encode('utf-8')).hexdigest()}"
        if extraction_method == "web_search":
            raise ValueError("Web search snippets must be extracted before evidence registration")
        if extraction_method == "rag" and not self._is_verified_rag_chunk(item, manifest_source):
            raise ValueError("RAG evidence must match a verified manifest snapshot chunk")
        if extraction_method == "text_extract" and (
            item.source.snapshot_status != "stored"
            or item.source.content_hash != text_content_hash(item.quote)
        ):
            raise ValueError("Extracted evidence text must match its stored snapshot")
        if extraction_method in {"rag", "text_extract"}:
            admission = item.semantic_admission
            expected_stage = {
                "rag": "rag_chunk",
                "text_extract": "web_body",
            }[extraction_method]
            if admission is not None and (
                not admission.is_registrable
                or admission.claim_id != claim_id
                or admission.source_id != item.source.id
                or admission.content_hash != content_hash
                or admission.stage != expected_stage
            ):
                raise ValueError("Evidence semantic admission does not match registration")
            if admission is not None:
                support_ids = [support.requirement_id for support in admission.requirement_supports]
                if (
                    len(support_ids) != len(set(support_ids))
                    or admission.covered_requirement_ids != support_ids
                    or any(
                        self._canonical_text(support.anchor) not in self._canonical_text(item.quote)
                        for support in admission.requirement_supports
                    )
                ):
                    raise ValueError("Evidence requirement support does not match registration")
        source = item.source.model_copy(
            update={
                "id": source_id,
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
                "canonical_source_id": canonical_source_id,
                "relationships": manifest_source.relationships
                if manifest_source
                else item.source.relationships,
                "temporal_observations": manifest_source.temporal_observations
                if manifest_source
                else item.source.temporal_observations,
                "independence_group": canonical_source_id
                or item.source.independence_group
                or source_id,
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
        semantic_admission = item.semantic_admission
        if semantic_admission is not None and semantic_admission.source_id != source.id:
            semantic_admission = semantic_admission.model_copy(update={"source_id": source.id})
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
            chunk_id=item.chunk_id if extraction_method == "rag" else None,
            content_hash=content_hash,
            fact_ids=source.fact_ids,
            independence_group=source.independence_group,
            temporal_observation_ids=[
                observation.id
                for observation in source.temporal_observations
                if observation.evidence_id is None
            ],
            semantic_admission=semantic_admission,
        )
        return source, evidence

    @staticmethod
    def _canonical_text(value: str) -> str:
        return re.sub(r"\s+", " ", value).strip().casefold()

    def _is_verified_rag_chunk(self, item: ToolItem, manifest_source) -> bool:
        if manifest_source is None or not item.chunk_id:
            return False
        if item.source.id != manifest_source.source_id:
            return False
        expected_prefix = f"{manifest_source.source_id}_CHUNK_"
        if not item.chunk_id.startswith(expected_prefix):
            return False
        try:
            index = int(item.chunk_id.removeprefix(expected_prefix))
        except ValueError:
            return False
        chunks = RagTool._chunks(
            RagTool._retrievable_text(
                self.manifest.snapshot_file(manifest_source).read_text(encoding="utf-8")
            )
        )
        return 1 <= index <= len(chunks) and chunks[index - 1] == item.quote

    @staticmethod
    def _evidence_id(claim_id: str, source_id: str, content_hash: str) -> str:
        digest = hashlib.sha256(f"{claim_id}:{source_id}:{content_hash}".encode()).hexdigest()[:10]
        return f"E_{digest}"

    @staticmethod
    def _chunk_id(source_id: str, content_hash: str) -> str:
        return f"{source_id}_{content_hash.removeprefix('sha256:')[:10]}"
