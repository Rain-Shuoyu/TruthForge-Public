"""Runtime data initialization."""

from __future__ import annotations

from truthforge.services.config import Settings
from truthforge.tools.case_memory import CaseMemoryTool
from truthforge.tools.rag import RagTool


def initialize_data(settings: Settings) -> dict[str, int]:
    runtime_dir = settings.runtime_dir
    rag_tool = RagTool(runtime_dir / "chroma_knowledge", settings.code_root / "data" / "rag_docs")
    memory_tool = CaseMemoryTool(
        runtime_dir / "case_memory.sqlite3", runtime_dir / "chroma_case_memory"
    )
    return {
        "rag_documents": rag_tool.index_documents(),
        "seed_cases": memory_tool.seed(
            settings.code_root / "data" / "seed_memory" / "verified_cases.json"
        ),
    }
