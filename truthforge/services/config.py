"""Configuration loading for TruthForge."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from truthforge.paths import CONFIG_DIR, DATA_DIR, OUTPUTS_DIR, REPOSITORY_ROOT

CODE_ROOT = REPOSITORY_ROOT

__all__ = ["CODE_ROOT", "CONFIG_DIR", "DATA_DIR", "OUTPUTS_DIR", "REPOSITORY_ROOT"]


def _load_env_file(path: Path) -> None:
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def _load_yaml(path: Path) -> dict[str, Any]:
    with path.open(encoding="utf-8") as file:
        return yaml.safe_load(file) or {}


@dataclass(frozen=True)
class Settings:
    model_provider: str
    model_name: str
    model_temperature: float
    model_timeout_seconds: int
    model_max_retries: int
    search_mode: str
    search_provider: str
    tavily_api_key: str
    max_search_results: int
    tavily_search_depth: str
    max_extracts_per_search: int
    text_extract_timeout_seconds: int
    max_search_steps_per_claim: int
    max_web_calls_per_claim: int
    max_forced_web_calls_per_claim: int
    max_revision_count: int
    max_total_graph_steps: int
    rag_top_k: int
    memory_top_k: int
    code_root: Path = CODE_ROOT

    @property
    def runtime_dir(self) -> Path:
        return self.code_root / "data" / "runtime"


class PromptCatalog:
    def __init__(self, content: dict[str, dict[str, str]]) -> None:
        self._content = content

    def system(self, agent_id: str) -> str:
        return self._content[agent_id]["system"]

    def version(self, agent_id: str) -> str:
        return self._content[agent_id]["version"]


def load_settings() -> Settings:
    _load_env_file(CODE_ROOT / ".env")
    config = _load_yaml(CONFIG_DIR / "model_config.yaml")

    def read(name: str, default: Any) -> Any:
        return os.getenv(f"TRUTHFORGE_{name}", config.get(name, default))

    return Settings(
        model_provider=str(read("MODEL_PROVIDER", "openai_compatible")),
        model_name=str(read("MODEL_NAME", "gpt-4o-mini")),
        model_temperature=float(read("MODEL_TEMPERATURE", 0)),
        model_timeout_seconds=int(read("MODEL_TIMEOUT_SECONDS", 30)),
        model_max_retries=int(read("MODEL_MAX_RETRIES", 1)),
        search_mode=str(read("SEARCH_MODE", "cache")),
        search_provider=str(read("SEARCH_PROVIDER", "tavily")),
        tavily_api_key=os.getenv("TAVILY_API_KEY", ""),
        max_search_results=int(read("MAX_SEARCH_RESULTS", 4)),
        tavily_search_depth=str(read("TAVILY_SEARCH_DEPTH", "advanced")),
        max_extracts_per_search=int(read("MAX_EXTRACTS_PER_SEARCH", 2)),
        text_extract_timeout_seconds=int(read("TEXT_EXTRACT_TIMEOUT_SECONDS", 12)),
        max_search_steps_per_claim=int(read("MAX_SEARCH_STEPS_PER_CLAIM", 4)),
        max_web_calls_per_claim=int(read("MAX_WEB_CALLS_PER_CLAIM", 1)),
        max_forced_web_calls_per_claim=int(read("MAX_FORCED_WEB_CALLS_PER_CLAIM", 1)),
        max_revision_count=int(read("MAX_REVISION_COUNT", 2)),
        max_total_graph_steps=int(read("MAX_TOTAL_GRAPH_STEPS", 40)),
        rag_top_k=int(read("RAG_TOP_K", 4)),
        memory_top_k=int(read("MEMORY_TOP_K", 3)),
    )


def load_prompts() -> PromptCatalog:
    return PromptCatalog(_load_yaml(CONFIG_DIR / "agent_prompts.yaml"))


def load_source_rules() -> dict[str, Any]:
    return _load_yaml(CONFIG_DIR / "source_rules.yaml")


def load_demo_cases() -> dict[str, dict[str, Any]]:
    return _load_yaml(CONFIG_DIR / "demo_cases.yaml")
