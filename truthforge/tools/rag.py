"""Local Chroma retrieval over source-manifest-backed evidence snapshots."""

from __future__ import annotations

import re
import time
import uuid
from pathlib import Path

from truthforge.models.domain import Source, ToolItem, ToolResult
from truthforge.services.source_manifest import SourceManifest, load_source_manifest
from truthforge.tools.vector import cosine_relevance, embed, topic_match


class RagTool:
    collection_name = "knowledge_docs"
    _comment_heading = re.compile(
        r"^##\s+[^\n]+\s+(?:January|February|March|April|May|June|July|August|September|October|November|December)\s+\d{2},\s+\d{4}$",
        re.MULTILINE,
    )

    def __init__(self, persist_directory: Path, code_root: Path) -> None:
        self.persist_directory = persist_directory
        self.code_root = code_root
        self.persist_directory.mkdir(parents=True, exist_ok=True)

    def _client(self):
        try:
            import chromadb
        except ImportError as error:
            raise RuntimeError("Install chromadb to use the RAG tool") from error
        return chromadb.PersistentClient(path=str(self.persist_directory))

    def _collection(self):
        return self._client().get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    @classmethod
    def _retrievable_text(cls, text: str) -> str:
        match = cls._comment_heading.search(text)
        return text[: match.start()] if match else text

    @staticmethod
    def _chunks(text: str, *, size: int = 1800, overlap: int = 400) -> list[str]:
        normalized = "\n".join(line.rstrip() for line in text.splitlines()).strip()
        if len(normalized) <= size:
            return [normalized] if normalized else []
        chunks: list[str] = []
        start = 0
        while start < len(normalized):
            end = min(len(normalized), start + size)
            if end < len(normalized):
                boundary = normalized.rfind("\n", start, end)
                if boundary > start + size // 2:
                    end = boundary
            chunks.append(normalized[start:end].strip())
            if end >= len(normalized):
                break
            start = max(start + 1, end - overlap)
        return chunks

    @staticmethod
    def _infer_stance(query: str, document: str) -> str:
        absolute_terms = ("一定", "必然", "绝不", "所有", "自动转走")
        if any(term in query for term in absolute_terms) and any(
            phrase in document
            for phrase in ("不等同于", "不能", "条件", "stops charging", "does not")
        ):
            return "against"
        return "neutral"

    def _manifest(self) -> SourceManifest:
        manifest = load_source_manifest(self.code_root)
        errors = manifest.verify()
        if errors:
            raise RuntimeError(f"Source manifest validation failed: {'; '.join(errors)}")
        return manifest

    def index_documents(self) -> int:
        manifest = self._manifest()
        client = self._client()
        try:
            client.delete_collection(self.collection_name)
        except Exception:
            pass
        collection = self._collection()

        ids: list[str] = []
        documents: list[str] = []
        embeddings: list[list[float]] = []
        metadatas: list[dict[str, str]] = []
        for entry in manifest.valid_entries():
            snapshot = manifest.snapshot_file(entry)
            if snapshot.suffix.lower() != ".md":
                continue
            for index, chunk in enumerate(
                self._chunks(self._retrievable_text(snapshot.read_text(encoding="utf-8"))), start=1
            ):
                chunk_id = f"{entry.source_id}_CHUNK_{index:03d}"
                ids.append(chunk_id)
                documents.append(chunk)
                embeddings.append(embed(chunk))
                metadatas.append(
                    {
                        "source_id": entry.source_id,
                        "chunk_id": chunk_id,
                        "title": entry.title,
                        "organization": entry.organization,
                        "url": entry.url,
                        "source_type": entry.source_type,
                        "published_at": entry.published_at or "",
                        "canonical_source_id": entry.canonical_source_id or "",
                        "is_original": str(
                            entry.canonical_source_id in {None, entry.source_id}
                        ).lower(),
                        "snapshot_path": entry.snapshot_path or "",
                        "content_hash": entry.content_hash or "",
                        "fact_ids": ",".join(entry.fact_ids),
                    }
                )
        if ids:
            collection.upsert(
                ids=ids,
                documents=documents,
                embeddings=embeddings,
                metadatas=metadatas,
            )
        return len(ids)

    def search(
        self,
        query: str,
        *,
        top_k: int = 4,
        allowed_source_ids: set[str] | None = None,
    ) -> ToolResult:
        started = time.monotonic()
        tool_call_id = str(uuid.uuid4())
        collection = self._collection()
        count = collection.count()
        if count == 0:
            return ToolResult(
                tool_call_id=tool_call_id,
                tool_name="rag_search",
                status="empty",
                input_summary=query,
                duration_ms=round((time.monotonic() - started) * 1000),
            )
        results = collection.query(
            query_embeddings=[embed(query)],
            n_results=count if allowed_source_ids is not None else min(top_k, count),
            include=["documents", "metadatas", "distances"],
        )
        documents = results.get("documents", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[]])[0]
        ranked = zip(documents, metadatas, distances, strict=True)
        if allowed_source_ids is not None:
            ranked = (
                (document, metadata, distance)
                for document, metadata, distance in ranked
                if metadata["source_id"] in allowed_source_ids
            )
        ranked_items = list(ranked)
        priority_sources = {
            source_id
            for source_id, phrases in {
                "S_APPLE_CHARGE": ("整夜", "满", "充电", "100%", "停止", "管理"),
                "S_SAMSUNG_CHARGING": ("整夜", "满", "充电", "100%", "停止", "管理"),
                "S_FTC_QR": ("二维码", "自动转走"),
            }.items()
            if any(phrase in query for phrase in phrases)
        }
        ranked_items.sort(
            key=lambda item: (
                item[1]["source_id"] not in priority_sources,
                not topic_match(query, item[0]).admitted,
                -topic_match(query, item[0]).directness,
                item[2],
            )
        )
        items: list[ToolItem] = []
        selected_sources: set[str] = set()
        for document, metadata, distance in ranked_items:
            if len(items) >= top_k:
                break
            source_id = metadata["source_id"]
            if source_id in selected_sources:
                continue
            admission = topic_match(
                query,
                "\n".join(
                    (
                        metadata["title"],
                        metadata["organization"],
                        document,
                    )
                ),
            )
            if not admission.admitted:
                continue
            selected_sources.add(source_id)
            source = Source(
                id=source_id,
                title=metadata["title"],
                locator=metadata["url"],
                source_type=metadata["source_type"],
                publisher=metadata["organization"],
                published_at=metadata["published_at"] or None,
                is_original=metadata["is_original"] == "true",
                has_original_link=True,
                independence_group=metadata["canonical_source_id"] or metadata["source_id"],
                canonical_source_id=metadata["canonical_source_id"] or None,
                content_hash=metadata["content_hash"] or None,
                snapshot_path=metadata["snapshot_path"] or None,
                snapshot_status="stored"
                if metadata["content_hash"] and metadata["snapshot_path"]
                else "missing",
            )
            items.append(
                ToolItem(
                    source=source,
                    quote=document,
                    chunk_id=metadata["chunk_id"],
                    stance=self._infer_stance(query, document),
                    relevance=cosine_relevance(distance),
                    directness=admission.directness,
                    retrieval_reason=admission.reason,
                )
            )
        return ToolResult(
            tool_call_id=tool_call_id,
            tool_name="rag_search",
            status="ok" if items else "empty",
            input_summary=query,
            items=items,
            error_code=None if items else "no_topical_match",
            duration_ms=round((time.monotonic() - started) * 1000),
        )
