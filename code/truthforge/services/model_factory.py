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
        self._model = ChatOpenAI(
            model=settings.model_name,
            temperature=settings.model_temperature,
            timeout=settings.model_timeout_seconds,
            max_retries=settings.model_max_retries,
        )

    def invoke_structured(
        self, system: str, payload: dict[str, Any], schema: type[SchemaT]
    ) -> SchemaT:
        structured_model = self._model.with_structured_output(schema)
        response = structured_model.invoke(
            [
                ("system", system),
                ("human", json.dumps(payload, ensure_ascii=False, default=str)),
            ]
        )
        return schema.model_validate(response)


def create_model(settings: Settings, *, fake_model: bool) -> StructuredModel:
    if fake_model:
        return FakeModel()
    if settings.model_provider == "openai_compatible":
        return OpenAICompatibleModel(settings)
    raise ValueError(f"Unsupported model provider: {settings.model_provider}")
