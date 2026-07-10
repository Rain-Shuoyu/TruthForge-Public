from truthforge.memory import initialize_data
from truthforge.services.config import load_settings
from truthforge.tools.case_memory import CaseMemoryTool


def test_case_memory_survives_new_repository_instance(tmp_path):
    tool = CaseMemoryTool(tmp_path / "memory.sqlite3", tmp_path / "chroma")
    tool.upsert_case(
        {
            "case_id": "case_1",
            "title": "手机整夜充电一定会爆炸",
            "truth": "风险受条件影响。",
            "verification_strategy": ["区分正常与异常使用"],
            "quality_status": "verified",
        }
    )
    restarted = CaseMemoryTool(tmp_path / "memory.sqlite3", tmp_path / "chroma")
    hits = restarted.search("手机整夜充电会不会爆炸")
    assert hits
    assert hits[0].memory_id == "case_1"
    assert hits[0].strategy == ["区分正常与异常使用"]


def test_seed_initialization_is_idempotent():
    settings = load_settings()
    first = initialize_data(settings)
    second = initialize_data(settings)
    assert first["rag_documents"] == second["rag_documents"]
    assert first["seed_cases"] == second["seed_cases"]
