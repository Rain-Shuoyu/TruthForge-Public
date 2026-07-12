import json

from main import run
from truthforge.services.config import load_settings


def _cases():
    settings = load_settings()
    return json.loads(
        (settings.code_root / "data" / "eval_cases" / "frozen_cases.json").read_text(
            encoding="utf-8"
        )
    )


def test_full_profile_satisfies_all_frozen_case_contracts():
    for case in _cases():
        result = run(
            case["query"],
            case_key=case["case_key"],
            search_mode="cache",
            fake_model=True,
            evaluation_mode=True,
        )
        valid_fact_ids = {
            fact_id
            for evidence in result["evidence_pool"]
            if evidence["status"] == "valid"
            for fact_id in evidence["fact_ids"]
        }

        assert result["final_verdict"]["label"] in case["expected_labels"]
        assert set(case["required_fact_ids"]) <= valid_fact_ids
        assert result["citation_guard_passed"] is True
        assert result["trace_refs"] == []


def test_evidence_insufficient_case_does_not_receive_unrelated_rag_sources():
    result = run(
        "某校园匿名群称某设备发生事故，但没有时间、地点和来源，是真的吗？",
        case_key="anonymous_campus_incident",
        search_mode="off",
        fake_model=True,
    )

    assert result["evidence_pool"] == []
    assert result["final_verdict"]["label"] == "缺乏证据"


def test_snapshot_retrieval_dates_do_not_create_timeline_conflicts():
    result = run(
        "网传手机整夜充电一定会爆炸，是真的吗？",
        case_key="battery_overnight",
        search_mode="cache",
        fake_model=True,
    )

    assert result["timeline_conflicts"] == []
