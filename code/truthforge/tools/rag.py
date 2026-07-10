"""Local Chroma retrieval over curated evidence documents."""

from __future__ import annotations

import time
import uuid
from pathlib import Path

from truthforge.models.domain import Source, ToolItem, ToolResult
from truthforge.tools.vector import cosine_relevance, embed


class RagTool:
    collection_name = "knowledge_docs"

    def __init__(self, persist_directory: Path, docs_directory: Path) -> None:
        self.persist_directory = persist_directory
        self.docs_directory = docs_directory
        self.persist_directory.mkdir(parents=True, exist_ok=True)

    def _collection(self):
        try:
            import chromadb
        except ImportError as error:
            raise RuntimeError("Install chromadb to use the RAG tool") from error
        client = chromadb.PersistentClient(path=str(self.persist_directory))
        return client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    @staticmethod
    def _document_id(path: Path) -> str:
        return f"doc_{path.stem}"

    def index_documents(self) -> int:
        collection = self._collection()
        documents = sorted(self.docs_directory.glob("*.md"))
        if not documents:
            return 0
        ids = [self._document_id(path) for path in documents]
        contents = [path.read_text(encoding="utf-8") for path in documents]
        collection.upsert(
            ids=ids,
            documents=contents,
            embeddings=[embed(content) for content in contents],
            metadatas=[
                {
                    "path": path.name,
                    "title": next(
                        (
                            line.removeprefix("# ").strip()
                            for line in content.splitlines()
                            if line.startswith("# ")
                        ),
                        path.stem,
                    ),
                    "source_type": "official" if "battery" in path.stem else "fact_check",
                }
                for path, content in zip(documents, contents, strict=True)
            ],
        )
        return len(documents)

    @staticmethod
    def _infer_stance(query: str, document: str) -> str:
        absolute_terms = ("一定", "必然", "绝不", "所有")
        if any(term in query for term in absolute_terms) and any(
            phrase in document for phrase in ("不等同于", "不能根据", "受", "条件")
        ):
            return "against"
        return "neutral"

    def search(self, query: str, *, top_k: int = 4) -> ToolResult:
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
            n_results=min(top_k, count),
            include=["documents", "metadatas", "distances"],
        )
        documents = results.get("documents", [[]])[0]
        metadatas = results.get("metadatas", [[]])[0]
        distances = results.get("distances", [[]])[0]
        items: list[ToolItem] = []
        for document, metadata, distance in zip(documents, metadatas, distances, strict=True):
            source = Source(
                id=f"source_{metadata['path']}",
                title=metadata["title"],
                locator=f"local://{metadata['path']}",
                source_type=metadata.get("source_type", "unknown"),
                publisher="TruthForge curated local corpus",
                is_original=True,
                has_original_link=True,
                independence_group=metadata["path"],
            )
            items.append(
                ToolItem(
                    source=source,
                    quote=document[:1200],
                    stance=self._infer_stance(query, document),
                    relevance=cosine_relevance(distance),
                    directness=0.7,
                )
            )
        return ToolResult(
            tool_call_id=tool_call_id,
            tool_name="rag_search",
            status="ok" if items else "empty",
            input_summary=query,
            items=items,
            duration_ms=round((time.monotonic() - started) * 1000),
        )
