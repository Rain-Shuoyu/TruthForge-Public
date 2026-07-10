"""Retrieve readable page text under conservative limits."""

from __future__ import annotations

import time
import uuid

import requests
import trafilatura

from truthforge.models.domain import Source, ToolItem, ToolResult


class TextExtractTool:
    def __init__(self, *, timeout_seconds: int = 12, max_bytes: int = 1_000_000) -> None:
        self.timeout_seconds = timeout_seconds
        self.max_bytes = max_bytes

    def extract(self, source: Source) -> ToolResult:
        started = time.monotonic()
        tool_call_id = str(uuid.uuid4())
        if not source.locator.startswith(("https://", "http://")):
            return ToolResult(
                tool_call_id=tool_call_id,
                tool_name="text_extract",
                status="empty",
                input_summary=source.locator,
                error_code="non_http_source",
                duration_ms=round((time.monotonic() - started) * 1000),
            )
        try:
            response = requests.get(
                source.locator,
                timeout=self.timeout_seconds,
                headers={"User-Agent": "TruthForge/0.1 course project"},
            )
            response.raise_for_status()
            if len(response.content) > self.max_bytes:
                raise ValueError("page_too_large")
            text = trafilatura.extract(response.text, include_comments=False) or ""
            if not text:
                return ToolResult(
                    tool_call_id=tool_call_id,
                    tool_name="text_extract",
                    status="empty",
                    input_summary=source.locator,
                    error_code="no_extractable_text",
                    duration_ms=round((time.monotonic() - started) * 1000),
                )
            return ToolResult(
                tool_call_id=tool_call_id,
                tool_name="text_extract",
                status="ok",
                input_summary=source.locator,
                items=[
                    ToolItem(
                        source=source,
                        quote=text[:4000],
                        stance="neutral",
                        relevance=0.5,
                        directness=0.65,
                    )
                ],
                duration_ms=round((time.monotonic() - started) * 1000),
            )
        except (requests.RequestException, ValueError) as error:
            return ToolResult(
                tool_call_id=tool_call_id,
                tool_name="text_extract",
                status="error",
                input_summary=source.locator,
                error_code=str(error),
                duration_ms=round((time.monotonic() - started) * 1000),
            )
