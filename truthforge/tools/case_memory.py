"""Persistent cross-run case memory backed by SQLite and Chroma."""

from __future__ import annotations

import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from truthforge.models.domain import MemoryHit
from truthforge.tools.vector import cosine_relevance, embed


class CaseMemoryTool:
    collection_name = "case_memory"

    def __init__(self, db_path: Path, chroma_path: Path) -> None:
        self.db_path = db_path
        self.chroma_path = chroma_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.chroma_path.mkdir(parents=True, exist_ok=True)
        self._initialize_database()

    def _connection(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.db_path)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize_database(self) -> None:
        with self._connection() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS cases (
                    case_id TEXT PRIMARY KEY,
                    title TEXT NOT NULL,
                    category TEXT NOT NULL,
                    rumor_pattern TEXT NOT NULL,
                    truth TEXT NOT NULL,
                    key_evidence_json TEXT NOT NULL,
                    strategy_json TEXT NOT NULL,
                    quality_status TEXT NOT NULL,
                    claim_hash TEXT NOT NULL UNIQUE,
                    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )

    def _collection(self):
        try:
            import chromadb
        except ImportError as error:
            raise RuntimeError("Install chromadb to use the case memory tool") from error
        client = chromadb.PersistentClient(path=str(self.chroma_path))
        return client.get_or_create_collection(
            name=self.collection_name,
            metadata={"hnsw:space": "cosine"},
        )

    @staticmethod
    def _claim_hash(title: str) -> str:
        import hashlib

        return hashlib.sha256("".join(title.lower().split()).encode("utf-8")).hexdigest()

    def upsert_case(self, case: dict[str, Any]) -> str:
        case_id = str(case.get("case_id") or uuid.uuid4())
        title = str(case["title"])
        claim_hash = self._claim_hash(title)
        with self._connection() as connection:
            existing = connection.execute(
                "SELECT case_id FROM cases WHERE claim_hash = ?", (claim_hash,)
            ).fetchone()
            if existing:
                case_id = str(existing["case_id"])
            connection.execute(
                """
                INSERT INTO cases (
                    case_id, title, category, rumor_pattern, truth, key_evidence_json,
                    strategy_json, quality_status, claim_hash
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(case_id) DO UPDATE SET
                    title=excluded.title, category=excluded.category,
                    rumor_pattern=excluded.rumor_pattern, truth=excluded.truth,
                    key_evidence_json=excluded.key_evidence_json,
                    strategy_json=excluded.strategy_json, quality_status=excluded.quality_status
                """,
                (
                    case_id,
                    title,
                    str(case.get("category", "unknown")),
                    str(case.get("rumor_pattern", "unknown")),
                    str(case["truth"]),
                    json.dumps(case.get("key_evidence", []), ensure_ascii=False),
                    json.dumps(case.get("verification_strategy", []), ensure_ascii=False),
                    str(case.get("quality_status", "provisional")),
                    claim_hash,
                ),
            )
        collection = self._collection()
        index_text = " ".join(
            [
                title,
                str(case.get("rumor_pattern", "")),
                str(case["truth"]),
                " ".join(case.get("verification_strategy", [])),
            ]
        )
        collection.upsert(
            ids=[case_id],
            documents=[index_text],
            embeddings=[embed(index_text)],
            metadatas=[{"quality_status": str(case.get("quality_status", "provisional"))}],
        )
        return case_id

    def seed(self, seed_path: Path) -> int:
        cases = json.loads(seed_path.read_text(encoding="utf-8"))
        for case in cases:
            self.upsert_case(case)
        return len(cases)

    def search(self, query: str, *, limit: int = 3) -> list[MemoryHit]:
        collection = self._collection()
        verified = collection.get(where={"quality_status": "verified"}, include=[])
        verified_count = len(verified.get("ids", []))
        if verified_count == 0:
            return []
        results = collection.query(
            query_embeddings=[embed(query)],
            n_results=min(limit, verified_count),
            where={"quality_status": "verified"},
            include=["distances"],
        )
        ids = results.get("ids", [[]])[0]
        distances = results.get("distances", [[]])[0]
        hits: list[MemoryHit] = []
        with self._connection() as connection:
            for case_id, distance in zip(ids, distances, strict=True):
                row = connection.execute(
                    "SELECT * FROM cases WHERE case_id = ?", (case_id,)
                ).fetchone()
                if row is None:
                    continue
                hits.append(
                    MemoryHit(
                        memory_id=case_id,
                        similarity=cosine_relevance(distance),
                        title=str(row["title"]),
                        strategy=json.loads(str(row["strategy_json"])),
                        quality_status=str(row["quality_status"]),
                    )
                )
        return hits

    def get_case(self, case_id: str) -> dict[str, Any] | None:
        with self._connection() as connection:
            row = connection.execute("SELECT * FROM cases WHERE case_id = ?", (case_id,)).fetchone()
        if row is None:
            return None
        return {
            "case_id": row["case_id"],
            "title": row["title"],
            "category": row["category"],
            "rumor_pattern": row["rumor_pattern"],
            "truth": row["truth"],
            "key_evidence": json.loads(row["key_evidence_json"]),
            "verification_strategy": json.loads(row["strategy_json"]),
            "quality_status": row["quality_status"],
        }
