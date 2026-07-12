"""Model adapters with deterministic offline behavior for tests and demos."""

from __future__ import annotations

import json
from typing import Any, Protocol, TypeVar

from pydantic import BaseModel

from truthforge.services.config import Settings

SchemaT = TypeVar("SchemaT", bound=BaseModel)


class StructuredModel(Protocol):
    def invoke_structured(
        self, system: str, payload: dict[str, Any], schema: type[SchemaT]
    ) -> SchemaT: ...


class FakeModel:
    """A deterministic model for offline tests; agents supply the deterministic decision."""

    def invoke_structured(
        self, system: str, payload: dict[str, Any], schema: type[SchemaT]
    ) -> SchemaT:
        fixture = payload.get("fixture")
        if fixture is None:
            raise RuntimeError("FakeModel requires an agent-provided fixture")
        if isinstance(fixture, str):
            fixture = json.loads(fixture)
        return schema.model_validate(fixture)


class OpenAICompatibleModel:
    def __init__(self, settings: Settings) -> None:
        try:
            from langchain_openai import ChatOpenAI
        except ImportError as error:
            raise RuntimeError("Install langchain-openai to use a live model") from error
        self._is_deepseek_v4 = settings.model_name.startswith("deepseek-v4-")
        model_kwargs: dict[str, Any] = {}
        if self._is_deepseek_v4:
            model_kwargs["extra_body"] = {"thinking": {"type": "disabled"}}
        self._model = ChatOpenAI(
            model=settings.model_name,
            temperature=settings.model_temperature,
            timeout=settings.model_timeout_seconds,
            max_retries=settings.model_max_retries,
            **model_kwargs,
        )

    def invoke_structured(
        self, system: str, payload: dict[str, Any], schema: type[SchemaT]
    ) -> SchemaT:
        if self._is_deepseek_v4:
            return self._invoke_deepseek_json_mode(system, payload, schema)
        structured_model = self._model.with_structured_output(
            schema,
            method="function_calling",
        )
        response = structured_model.invoke(
            [
                ("system", system),
                ("human", json.dumps(payload, ensure_ascii=False, default=str)),
            ]
        )
        return schema.model_validate(response)

    def _invoke_deepseek_json_mode(
        self, system: str, payload: dict[str, Any], schema: type[SchemaT]
    ) -> SchemaT:
        schema_json = json.dumps(schema.model_json_schema(), ensure_ascii=False)
        message = (
            f"{system}\n\n"
            "只返回一个符合以下 JSON Schema 的 JSON 对象。"
            "不要使用 Markdown 代码块，不要输出解释文字。\n"
            f"JSON Schema:\n{schema_json}"
        )
        response = self._model.invoke(
            [
                ("system", message),
                ("human", json.dumps(payload, ensure_ascii=False, default=str)),
            ],
            response_format={"type": "json_object"},
        )
        if not isinstance(response.content, str):
            raise RuntimeError("DeepSeek returned a non-text JSON response")
        return schema.model_validate_json(response.content)


def create_model(settings: Settings, *, fake_model: bool) -> StructuredModel:
    if fake_model:
        return FakeModel()
    if settings.model_provider == "openai_compatible":
        return OpenAICompatibleModel(settings)
    raise ValueError(f"Unsupported model provider: {settings.model_provider}")
