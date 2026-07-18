"""Search provider contracts and Tavily implementation."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol
from urllib.parse import urlparse


@dataclass(frozen=True)
class SearchResult:
    title: str
    url: str
    snippet: str
    published_at: str | None
    provider: str
    domain: str
    raw_content: str | None = None

class SearchProvider(Protocol):
    name: str

    def search(self, query: str, *, max_results: int) -> list[SearchResult]: ...


class SearchProviderError(RuntimeError):
    pass


class TavilySearchProvider:
    name = "tavily"

    def __init__(self, api_key: str, *, search_depth: str = "advanced") -> None:
        if not api_key:
            raise SearchProviderError("missing_tavily_api_key")
        if search_depth not in {"basic", "advanced"}:
            raise ValueError("Tavily search_depth must be 'basic' or 'advanced'")
        self.api_key = api_key
        self.search_depth = search_depth

    def search(self, query: str, *, max_results: int) -> list[SearchResult]:
        try:
            from tavily import TavilyClient
        except ImportError as error:
            raise SearchProviderError("tavily_dependency_missing") from error
        try:
            response = TavilyClient(api_key=self.api_key).search(
                query=query,
                max_results=max_results,
                search_depth=self.search_depth,
                include_raw_content="markdown",
            )
        except Exception as error:
            raise SearchProviderError(f"tavily_{type(error).__name__.lower()}") from error
        results = response.get("results", []) if isinstance(response, dict) else []
        return [
            SearchResult(
                title=str(item.get("title") or item.get("url") or "Untitled result"),
                url=str(item["url"]),
                snippet=str(item.get("content") or ""),
                published_at=str(item["published_date"]) if item.get("published_date") else None,
                provider=self.name,
                domain=urlparse(str(item["url"])).netloc,
                raw_content=str(item["raw_content"]) if item.get("raw_content") else None,
            )
            for item in results
            if item.get("url")
        ]
