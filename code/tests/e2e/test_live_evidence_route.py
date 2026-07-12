from main import run
from truthforge.models.domain import Source, ToolItem, ToolResult


def _web_result(*items):
    return ToolResult(
        tool_call_id="search-1",
        tool_name="web_search",
        status="ok",
        input_summary="最新事故今天刚刚发生",
        items=list(items),
    )


def _item(index):
    return ToolItem(
        source=Source(
            id=f"web_{index}",
            title=f"Source {index}",
            locator=f"https://example.test/{index}",
            provider="tavily",
        ),
        quote=f"Snippet {index}",
        stance="neutral",
    )


def _extract(source, text):
    return ToolResult(
        tool_call_id=f"extract-{source.id}",
        tool_name="text_extract",
        status="ok",
        input_summary=source.locator,
        items=[ToolItem(source=source, quote=text, stance="neutral", directness=0.8)],
    )


def test_web_route_persists_at_most_two_extracted_sources(monkeypatch):
    def search(self, *_args, **_kwargs):
        return _web_result(_item(1), _item(2), _item(3))

    def extract(self, source):
        return _extract(source, f"Extracted body for {source.id}")

    monkeypatch.setattr("truthforge.tools.web_search.WebSearchTool.search", search)
    monkeypatch.setattr("truthforge.tools.text_extract.TextExtractTool.extract", extract)
    monkeypatch.setattr("truthforge.tools.rag.RagTool.search", lambda *_args, **_kwargs: ToolResult(
        tool_call_id="rag-1", tool_name="rag_search", status="empty", input_summary="query"
    ))
    result = run(
        "某事故今天刚刚发生，是真的吗？",
        case_key=None,
        search_mode="live",
        fake_model=True,
        evaluation_mode=True,
    )

    extracted = [item for item in result["evidence_pool"] if item["extraction_method"] == "text_extract"]
    assert len(extracted) == 2
    assert all(item["status"] == "valid" for item in extracted)
    assert len({item["source_id"] for item in extracted}) == 2


def test_tavily_raw_content_is_snapshotted_without_http_extraction(monkeypatch):
    def search(self, *_args, **_kwargs):
        return _web_result(
            _item(1).model_copy(update={"raw_content": "Verified provider body " * 30})
        )

    def extract(*_args, **_kwargs):
        raise AssertionError("provider raw content should not invoke HTTP extraction")

    monkeypatch.setattr("truthforge.tools.web_search.WebSearchTool.search", search)
    monkeypatch.setattr("truthforge.tools.text_extract.TextExtractTool.extract", extract)
    monkeypatch.setattr("truthforge.tools.rag.RagTool.search", lambda *_args, **_kwargs: ToolResult(
        tool_call_id="rag-1", tool_name="rag_search", status="empty", input_summary="query"
    ))
    result = run(
        "某事故今天刚刚发生，是真的吗？",
        case_key=None,
        search_mode="auto",
        fake_model=True,
        evaluation_mode=True,
    )

    assert any(
        item["extraction_method"] == "text_extract" and item["status"] == "valid"
        for item in result["evidence_pool"]
    )


    def search(self, *_args, **_kwargs):
        return _web_result(_item(1))

    def extract(self, source):
        return ToolResult(
            tool_call_id="extract-1",
            tool_name="text_extract",
            status="error",
            input_summary=source.locator,
            error_code="timeout",
        )

    monkeypatch.setattr("truthforge.tools.web_search.WebSearchTool.search", search)
    monkeypatch.setattr("truthforge.tools.text_extract.TextExtractTool.extract", extract)
    monkeypatch.setattr("truthforge.tools.rag.RagTool.search", lambda *_args, **_kwargs: ToolResult(
        tool_call_id="rag-1", tool_name="rag_search", status="empty", input_summary="query"
    ))
    result = run(
        "某事故今天刚刚发生，是真的吗？",
        case_key=None,
        search_mode="live",
        fake_model=True,
        evaluation_mode=True,
    )

    assert result["status"] == "completed"
    assert result["final_verdict"]["label"] == "缺乏证据"
    assert any(item["status"] == "snippet_only" for item in result["evidence_pool"])
