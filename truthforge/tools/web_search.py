"""Tavily-backed web search with explicit cache, live, and auto modes."""

from __future__ import annotations

import hashlib
import json
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

from truthforge.models.domain import Source, ToolItem, ToolResult
from truthforge.tools.search_provider import SearchProvider, SearchProviderError, SearchResult
from truthforge.tools.vector import tokenize, topic_match


class WebSearchTool:
    def __init__(
        self,
        cache_path: Path,
        provider: SearchProvider | None,
        *,
        fixture_cache_path: Path | None = None,
        max_results: int = 4,
    ) -> None:
        self.cache_path = cache_path
        self.fixture_cache_path = fixture_cache_path
        self.provider = provider
        self.max_results = max_results

    def cache_key(self, query: str) -> str:
        normalized = " ".join(tokenize(query))
        provider = self.provider.name if self.provider else "tavily"
        digest = hashlib.sha256(f"{provider}:{self.max_results}:{normalized}".encode()).hexdigest()
        return f"query_{digest[:16]}"

    def _cache(self, path: Path | None = None) -> dict[str, list[dict[str, str]]]:
        path = path or self.cache_path
        if not path.exists():
            return {}
        return json.loads(path.read_text(encoding="utf-8"))

    def _cached_items(
        self,
        query: str,
        cache_key: str | None,
        *,
        include_fixture: bool,
    ) -> list[dict[str, str]]:
        cache = self._cache()
        key = cache_key or self.cache_key(query)
        if key in cache:
            return cache[key]
        if cache_key and include_fixture and self.fixture_cache_path:
            fixtures = self._cache(self.fixture_cache_path)
            if cache_key in fixtures:
                return fixtures[cache_key]
        return []

    def store_cache(self, query: str, entries: list[dict[str, str]]) -> None:
        admitted_entries = [
            entry
            for entry in entries
            if topic_match(query, f"{entry['title']}\n{entry['snippet']}").admitted
        ]
        if not admitted_entries:
            return
        cache = self._cache()
        cache[self.cache_key(query)] = admitted_entries
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(json.dumps(cache, ensure_ascii=False, indent=2), encoding="utf-8")

    def search(self, query: str, *, mode: str, cache_key: str | None = None) -> ToolResult:
        started = time.monotonic()
        tool_call_id = str(uuid.uuid4())
        if mode == "off":
            return ToolResult(
                tool_call_id=tool_call_id,
                tool_name="web_search",
                status="empty",
                input_summary=query,
                error_code="search_disabled",
                duration_ms=round((time.monotonic() - started) * 1000),
            )
        if mode not in {"cache", "live", "auto"}:
            raise ValueError(f"Unsupported search mode: {mode}")
        if mode in {"cache", "auto"}:
            entries = self._cached_items(
                query,
                cache_key,
                include_fixture=mode == "cache",
            )
            if entries:
                return self._to_result(tool_call_id, query, entries, True, started)
            if mode == "cache":
                return self._to_result(tool_call_id, query, [], True, started)
        if self.provider is None:
            return ToolResult(
                tool_call_id=tool_call_id,
                tool_name="web_search",
                status="error",
                input_summary=query,
                error_code="missing_tavily_api_key",
                duration_ms=round((time.monotonic() - started) * 1000),
            )
        try:
            entries = [self._entry(item) for item in self.provider.search(query, max_results=self.max_results)]
            return self._to_result(tool_call_id, query, entries, False, started)
        except SearchProviderError as error:
            return ToolResult(
                tool_call_id=tool_call_id,
                tool_name="web_search",
                status="error",
                input_summary=query,
                error_code=str(error),
                duration_ms=round((time.monotonic() - started) * 1000),
            )

    @staticmethod
    def _entry(item: SearchResult) -> dict[str, str]:
        return {
            "title": item.title,
            "url": item.url,
            "snippet": item.snippet,
            "source_type": "unknown",
            "publisher": item.domain,
            "published_at": item.published_at or "",
            "provider": item.provider,
            "raw_content": item.raw_content or "",
            "snapshot_path": "",
            "content_hash": "",
            "stance": "neutral",
        }

    @staticmethod
    def _to_result(
        tool_call_id: str,
        query: str,
        entries: list[dict[str, str]],
        cache_hit: bool,
        started: float,
    ) -> ToolResult:
        items: list[ToolItem] = []
        for entry in entries:
            admission = topic_match(query, f"{entry['title']}\n{entry['snippet']}")
            if not admission.admitted:
                continue
            items.append(
                ToolItem(
                    source=Source(
                        id=f"web_{uuid.uuid5(uuid.NAMESPACE_URL, entry['url']).hex[:12]}",
                        title=entry["title"],
                        locator=entry["url"],
                        source_type=entry.get("source_type", "unknown"),
                        publisher=entry.get("publisher") or None,
                        published_at=entry.get("published_at") or None,
                        has_original_link=True,
                        independence_group=urlparse(entry["url"]).netloc or entry["url"],
                        provider=entry.get("provider") or None,
                        content_hash=entry.get("content_hash") or None,
                        snapshot_path=entry.get("snapshot_path") or None,
                        access_status="available"
                        if entry.get("content_hash") and entry.get("snapshot_path")
                        else "not_checked",
                        snapshot_status="stored"
                        if entry.get("content_hash") and entry.get("snapshot_path")
                        else "missing",
                    ),
                    quote=entry["snippet"],
                    raw_content=entry.get("raw_content") or None,
                    stance=entry.get("stance", "neutral"),
                    relevance=admission.directness,
                    directness=admission.directness,
                    retrieval_reason=admission.reason,
                )
            )
        return ToolResult(
            tool_call_id=tool_call_id,
            tool_name="web_search",
            status="ok" if items else "empty",
            input_summary=query,
            items=items,
            cache_hit=cache_hit,
            error_code=None if items else "no_topical_match",
            duration_ms=round((time.monotonic() - started) * 1000),
        )
