from main import run


def test_offline_demo_runs_eight_agent_roles_and_generates_report():
    result = run(
        "网传手机整夜充电一定会爆炸，是真的吗？",
        case_key="battery_overnight",
        search_mode="cache",
        fake_model=True,
    )
    assert result["status"] == "completed"
    assert result["final_verdict"]["label"] == "误导性表述"
    assert result["evidence_pool"]
    assert result["memory_hits"]
    assert "核心依据" in result["full_report"]
    assert result["trace_refs"]
