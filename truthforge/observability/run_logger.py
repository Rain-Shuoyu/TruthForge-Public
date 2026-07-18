"""Structured JSONL run logging."""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Callable
from pathlib import Path
from threading import Lock
from typing import Any

from truthforge.models.domain import AgentEvent

_SECRET_KEY = re.compile(r"(api[_-]?key|authorization|token|secret)", re.IGNORECASE)


class RunLogger:
    def __init__(
        self,
        log_dir: Path,
        run_id: str,
        thread_id: str,
        event_callback: Callable[[dict[str, Any]], None] | None = None,
    ) -> None:
        self.run_id = run_id
        self.thread_id = thread_id
        self.path = log_dir / f"{run_id}.jsonl"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._event_callback = event_callback
        self._lock = Lock()

    @staticmethod
    def _redact(value: Any) -> Any:
        if isinstance(value, dict):
            return {
                key: "[REDACTED]" if _SECRET_KEY.search(key) else RunLogger._redact(item)
                for key, item in value.items()
            }
        if isinstance(value, list):
            return [RunLogger._redact(item) for item in value]
        return value

    def emit(
        self,
        event_type: str,
        *,
        node: str | None = None,
        agent_id: str | None = None,
        tool_name: str | None = None,
        prompt_version: str | None = None,
        input_refs: list[str] | None = None,
        output_refs: list[str] | None = None,
        route_reason: str | None = None,
        memory_ids: list[str] | None = None,
        latency_ms: int | None = None,
        status: str = "ok",
        message: str | None = None,
    ) -> AgentEvent:
        event = AgentEvent(
            event_id=str(uuid.uuid4()),
            event_type=event_type,
            run_id=self.run_id,
            thread_id=self.thread_id,
            node=node,
            agent_id=agent_id,
            tool_name=tool_name,
            prompt_version=prompt_version,
            input_refs=input_refs or [],
            output_refs=output_refs or [],
            route_reason=route_reason,
            memory_ids=memory_ids or [],
            latency_ms=latency_ms,
            status=status,
            message=message,
        )
        payload = self._redact(event.model_dump(mode="json"))
        line = json.dumps(payload, ensure_ascii=False)
        with self._lock, self.path.open("a", encoding="utf-8") as file:
            file.write(f"{line}\n")
        if self._event_callback is not None:
            try:
                self._event_callback(payload)
            except Exception:
                pass
        return event
