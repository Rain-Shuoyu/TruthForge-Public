from pydantic import BaseModel

from truthforge.services.config import Settings
from truthforge.services.model_factory import OpenAICompatibleModel


class ResponseSchema(BaseModel):
    answer: str


class _StructuredModel:
    def invoke(self, _messages):
        return ResponseSchema(answer="ok")


class _JsonResponse:
    content = '{"answer": "ok"}'


class _ChatModel:
    def __init__(self):
        self.method = None
        self.schema = None
        self.invoke_kwargs = None

    def with_structured_output(self, schema, *, method):
        self.schema = schema
        self.method = method
        return _StructuredModel()

    def invoke(self, _messages, **kwargs):
        self.invoke_kwargs = kwargs
        return _JsonResponse()


def make_settings(model_name: str) -> Settings:
    return Settings(
        model_provider="openai_compatible",
        model_name=model_name,
        model_temperature=0,
        model_timeout_seconds=30,
        model_max_retries=1,
        search_mode="cache",
        search_provider="tavily",
        tavily_api_key="",
        max_search_results=4,
        tavily_search_depth="advanced",
        max_extracts_per_search=2,
        text_extract_timeout_seconds=12,
        max_search_steps_per_claim=4,
        max_web_calls_per_claim=1,
        max_forced_web_calls_per_claim=1,
        max_revision_count=2,
        max_total_graph_steps=40,
        rag_top_k=4,
        memory_top_k=3,
    )


def test_deepseek_v4_adapter_uses_json_mode_and_disables_thinking(monkeypatch):
    chat_model = _ChatModel()
    constructor_kwargs = {}

    def fake_chat_model(**kwargs):
        constructor_kwargs.update(kwargs)
        return chat_model

    monkeypatch.setattr("langchain_openai.ChatOpenAI", fake_chat_model)
    model = OpenAICompatibleModel(make_settings("deepseek-v4-pro"))

    response = model.invoke_structured("system", {"query": "test"}, ResponseSchema)

    assert response.answer == "ok"
    assert chat_model.method is None
    assert chat_model.invoke_kwargs == {"response_format": {"type": "json_object"}}
    assert constructor_kwargs["extra_body"] == {"thinking": {"type": "disabled"}}


def test_other_openai_compatible_adapter_uses_function_calling(monkeypatch):
    chat_model = _ChatModel()
    monkeypatch.setattr("langchain_openai.ChatOpenAI", lambda **_kwargs: chat_model)
    model = OpenAICompatibleModel(make_settings("gpt-4o-mini"))

    response = model.invoke_structured("system", {"query": "test"}, ResponseSchema)

    assert response.answer == "ok"
    assert chat_model.schema is ResponseSchema
    assert chat_model.method == "function_calling"
