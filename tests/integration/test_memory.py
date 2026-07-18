from main import run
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


def test_verified_memory_changes_evidence_plan_and_no_memory_cannot_read_it():
    query = "手机彻夜连接充电器会必然爆炸吗？"
    with_memory = run(
        query,
        case_key="battery_overnight",
        search_mode="cache",
        fake_model=True,
        profile="full",
        evaluation_mode=True,
    )
    without_memory = run(
        query,
        case_key="battery_overnight",
        search_mode="cache",
        fake_model=True,
        profile="no_memory",
        evaluation_mode=True,
    )

    with_memory_actions = with_memory["evidence_actions"]
    without_memory_actions = without_memory["evidence_actions"]
    assert any(
        action["memory_strategy_applied"] and "tech_001" in action["memory_ids"]
        for action in with_memory_actions
    )
    assert all(action["query"].startswith(query.rstrip("？?。.")) for action in with_memory_actions)
    assert all(not action["memory_strategy_applied"] for action in without_memory_actions)
    assert all(not action["memory_ids"] for action in without_memory_actions)
    assert with_memory["final_verdict"]["label"] == without_memory["final_verdict"]["label"]
    assert all(item["claim_id"] for item in with_memory["evidence_pool"])
