"""Web search with explicit offline cache mode."""

from __future__ import annotations

import json
import re
import time
import uuid
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

import requests

from truthforge.models.domain import Source, ToolItem, ToolResult
from truthforge.tools.vector import tokenize


class WebSearchTool:
    def __init__(self, cache_path: Path, *, timeout_seconds: int = 12) -> None:
        self.cache_path = cache_path
        self.timeout_seconds = timeout_seconds

    def _cached_items(self, query: str, cache_key: str | None) -> list[dict[str, str]]:
        cache = (
            json.loads(self.cache_path.read_text(encoding="utf-8"))
            if self.cache_path.exists()
            else {}
        )
        if cache_key and cache_key in cache:
            return cache[cache_key]
        query_tokens = set(tokenize(query))
        ranked: list[tuple[float, dict[str, str]]] = []
        for entries in cache.values():
            for entry in entries:
                text = f"{entry['title']} {entry['snippet']}"
                overlap = len(query_tokens & set(tokenize(text)))
                if overlap:
                    ranked.append((overlap, entry))
        return [entry for _, entry in sorted(ranked, key=lambda pair: pair[0], reverse=True)]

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
        if mode == "cache":
            entries = self._cached_items(query, cache_key)
            return self._to_result(tool_call_id, query, entries, True, started)
        if mode != "live":
            raise ValueError(f"Unsupported search mode: {mode}")
        try:
            response = requests.get(
                "https://html.duckduckgo.com/html/",
                params={"q": query},
                headers={"User-Agent": "TruthForge/0.1 course project"},
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            entries = self._parse_duckduckgo(response.text)
            return self._to_result(tool_call_id, query, entries, False, started)
        except requests.RequestException as error:
            return ToolResult(
                tool_call_id=tool_call_id,
                tool_name="web_search",
                status="error",
                input_summary=query,
                error_code=type(error).__name__,
                duration_ms=round((time.monotonic() - started) * 1000),
            )

    @staticmethod
    def _parse_duckduckgo(html: str) -> list[dict[str, str]]:
        pattern = re.compile(
            r'class="result__a"[^>]*href="(?P<url>[^"]+)"[^>]*>(?P<title>.*?)</a>.*?'
            r'class="result__snippet"[^>]*>(?P<snippet>.*?)</a>',
            re.DOTALL,
        )
        entries: list[dict[str, str]] = []
        for match in pattern.finditer(html):
            raw_url = re.sub(r"<.*?>", "", match.group("url"))
            parsed = parse_qs(urlparse(unquote(raw_url)).query)
            url = parsed.get("uddg", [raw_url])[0]
            entries.append(
                {
                    "title": re.sub(r"<.*?>", "", match.group("title")).strip(),
                    "url": url,
                    "snippet": re.sub(r"<.*?>", "", match.group("snippet")).strip(),
                    "source_type": "unknown",
                    "publisher": "DuckDuckGo result",
                    "published_at": "",
                    "stance": "neutral",
                }
            )
        return entries[:5]

    @staticmethod
    def _to_result(
        tool_call_id: str,
        query: str,
        entries: list[dict[str, str]],
        cache_hit: bool,
        started: float,
    ) -> ToolResult:
        items = [
            ToolItem(
                source=Source(
                    id=f"web_{index}_{uuid.uuid5(uuid.NAMESPACE_URL, entry['url']).hex[:10]}",
                    title=entry["title"],
                    locator=entry["url"],
                    source_type=entry.get("source_type", "unknown"),
                    publisher=entry.get("publisher") or None,
                    published_at=entry.get("published_at") or None,
                    has_original_link=True,
                    independence_group=entry["url"],
                ),
                quote=entry["snippet"],
                stance=entry.get("stance", "neutral"),
                relevance=0.65,
                directness=0.45,
            )
            for index, entry in enumerate(entries)
        ]
        return ToolResult(
            tool_call_id=tool_call_id,
            tool_name="web_search",
            status="ok" if items else "empty",
            input_summary=query,
            items=items,
            cache_hit=cache_hit,
            duration_ms=round((time.monotonic() - started) * 1000),
        )
