"""Shared agent runtime and audited structured model calls."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, TypeVar

from pydantic import BaseModel

from truthforge.observability import RunLogger
from truthforge.services.config import PromptCatalog
from truthforge.services.model_factory import StructuredModel

SchemaT = TypeVar("SchemaT", bound=BaseModel)


@dataclass
class AgentContext:
    model: StructuredModel
    prompts: PromptCatalog
    logger: RunLogger


class BaseAgent:
    agent_id: str

    def __init__(self, context: AgentContext) -> None:
        self.context = context

    def _call(
        self, schema: type[SchemaT], payload: dict[str, Any], *, input_refs: list[str]
    ) -> SchemaT:
        version = self.context.prompts.version(self.agent_id)
        self.context.logger.emit(
            "agent_start",
            node=self.agent_id,
            agent_id=self.agent_id,
            prompt_version=version,
            input_refs=input_refs,
            status="started",
        )
        started = time.monotonic()
        self.context.logger.emit(
            "model_call",
            node=self.agent_id,
            agent_id=self.agent_id,
            prompt_version=version,
            input_refs=input_refs,
            status="started",
        )
        try:
            result = self.context.model.invoke_structured(
                self.context.prompts.system(self.agent_id), payload, schema
            )
        except Exception as first_error:
            try:
                result = self.context.model.invoke_structured(
                    (
                        f"{self.context.prompts.system(self.agent_id)}\n\n"
                        "上一次输出未通过 Pydantic 校验。只返回符合目标 JSON Schema 的对象，"
                        "不要回显输入字段或 fixture。"
                    ),
                    {**payload, "validation_error": type(first_error).__name__},
                    schema,
                )
            except Exception as error:
                self.context.logger.emit(
                    "agent_end",
                    node=self.agent_id,
                    agent_id=self.agent_id,
                    prompt_version=version,
                    input_refs=input_refs,
                    latency_ms=round((time.monotonic() - started) * 1000),
                    status="error",
                    message=type(error).__name__,
                )
                raise
        self.context.logger.emit(
            "model_call",
            node=self.agent_id,
            agent_id=self.agent_id,
            prompt_version=version,
            input_refs=input_refs,
            latency_ms=round((time.monotonic() - started) * 1000),
        )
        self.context.logger.emit(
            "agent_end",
            node=self.agent_id,
            agent_id=self.agent_id,
            prompt_version=version,
            input_refs=input_refs,
            latency_ms=round((time.monotonic() - started) * 1000),
            output_refs=[schema.__name__],
        )
        return result
