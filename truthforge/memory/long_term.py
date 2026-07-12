"""Long-term case memory configuration."""

from pathlib import Path

from truthforge.tools.case_memory import CaseMemoryTool


def create_case_memory(runtime_dir: Path) -> CaseMemoryTool:
    return CaseMemoryTool(
        db_path=runtime_dir / "case_memory.sqlite3",
        chroma_path=runtime_dir / "chroma_case_memory",
    )
