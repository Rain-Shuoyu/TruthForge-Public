from pathlib import Path

from truthforge.tools.search_provider import SearchProviderError, SearchResult
from truthforge.tools.web_search import WebSearchTool


class Provider:
    name = "tavily"

    def __init__(self, results=None, error=None):
        self.results = results or []
        self.error = error
        self.calls = 0

    def search(self, _query, *, max_results):
        self.calls += 1
        assert max_results == 4
        if self.error:
            raise self.error
        return self.results


def result():
    return SearchResult(
        title="Lithium battery charging safety guidance",
        url="https://example.test/evidence",
        snippet="Guidance on charging a lithium battery with an approved charger.",
        published_at="2026-07-11",
        provider="tavily",
        domain="example.test",
        raw_content="## Verified article\n\nThis is the extracted Markdown body with sufficient context.",
    )


def test_live_uses_provider_and_returns_structured_result(tmp_path):
    provider = Provider([result()])
    tool = WebSearchTool(tmp_path / "cache.json", provider)

    response = tool.search("lithium battery charging", mode="live")

    assert response.status == "ok"
    assert response.cache_hit is False
    assert response.items[0].source.provider == "tavily"
    assert response.items[0].raw_content == result().raw_content
    assert provider.calls == 1


def test_live_without_provider_returns_structured_error(tmp_path):
    response = WebSearchTool(tmp_path / "cache.json", None).search(
        "lithium battery charging", mode="live"
    )

    assert response.status == "error"
    assert response.error_code == "missing_tavily_api_key"


def test_auto_writes_and_reuses_runtime_cache(tmp_path):
    provider = Provider([result()])
    cache_path = tmp_path / "cache.json"
    tool = WebSearchTool(cache_path, provider)

    first = tool.search("lithium battery charging", mode="auto")
    tool.store_cache(
        "lithium battery charging",
        [
            {
                "title": "Lithium battery charging safety guidance",
                "url": "https://example.test/evidence",
                "snippet": "Guidance on charging a lithium battery with an approved charger.",
                "source_type": "unknown",
                "publisher": "example.test",
                "published_at": "2026-07-11",
                "provider": "tavily",
                "stance": "neutral",
            }
        ],
    )
    second = tool.search("lithium battery charging", mode="auto")

    assert first.status == "ok"
    assert second.cache_hit is True
    assert provider.calls == 1
    assert cache_path.exists()


def test_provider_error_is_structured(tmp_path):
    tool = WebSearchTool(tmp_path / "cache.json", Provider(error=SearchProviderError("tavily_timeout")))

    response = tool.search("lithium battery charging", mode="live")

    assert response.status == "error"
    assert response.error_code == "tavily_timeout"


def test_cache_mode_can_read_explicit_demo_fixture(tmp_path):
    fixture = Path(__file__).parents[2] / "data" / "search_cache" / "demo_searches.json"
    response = WebSearchTool(tmp_path / "cache.json", None, fixture_cache_path=fixture).search(
        "锂电池充电风险", mode="cache", cache_key="battery_overnight"
    )

    assert response.status == "ok"
    assert response.cache_hit is True
