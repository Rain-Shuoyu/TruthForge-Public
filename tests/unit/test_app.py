import json
from pathlib import Path
from typing import Any

from streamlit.testing.v1 import AppTest

RUN_ID = "00000000-0000-4000-8000-000000000001"


def render_with_dependencies(tmp_path, calls):
    import hashlib

    from app import render_app

    snapshot = "Verified snapshot body\n"
    digest = hashlib.sha256(snapshot.encode()).hexdigest()

    def runner(query, **kwargs):
        calls.append({"query": query, **kwargs})
        return {
            "run_id": "00000000-0000-4000-8000-000000000001",
            "thread_id": "thread_00000000-0000-4000-8000-000000000001",
            "status": "completed",
            "claims": [{"id": "C1", "text": "自定义主张"}],
            "final_verdict": {
                "label": "误导性表述",
                "confidence": 0.82,
                "reasoning_summary": "需要保留条件。",
                "claim_results": [
                    {
                        "claim_id": "C1",
                        "label": "误导性表述",
                        "confidence": 0.82,
                        "rationale": "证据不支持绝对化结论。",
                        "evidence_ids": ["E1"],
                        "missing_evidence": [],
                    }
                ],
            },
            "citation_guard_passed": True,
            "allowed_evidence_by_claim": {"C1": ["E1"]},
            "citation_errors": [],
            "revision_count": 1,
            "key_conclusions": [
                {"conclusion_id": "K1", "claim_id": "C1", "text": "需要结合条件判断。"}
            ],
            "sources": {
                "S1": {
                    "id": "S1",
                    "title": "官方安全说明",
                    "publisher": "测试机构",
                    "locator": "https://example.test/source",
                    "snapshot_status": "stored",
                    "snapshot_path": "data/source_snapshots/S1.md",
                    "content_hash": f"sha256:{digest}",
                    "independence_group": "S1",
                    "relationships": [{"relation": "original"}],
                    "temporal_observations": [{"id": "T1", "role": "publication"}],
                }
            },
            "evidence_pool": [
                {
                    "id": "E1",
                    "claim_id": "C1",
                    "source_id": "S1",
                    "quote": "来源正文。",
                    "stance": "against",
                    "relevance": 0.9,
                    "directness": 0.8,
                    "extraction_method": "rag",
                    "status": "valid",
                    "independence_group": "S1",
                    "temporal_observation_ids": ["T1"],
                }
            ],
            "evidence_actions": [{"claim_id": "C1", "action": "rag_search"}],
            "retrieval_outcomes": {
                "C1": {
                    "last_attempt": {
                        "action": "rag_search",
                        "status": "ok",
                        "error_code": None,
                        "forced": False,
                    }
                }
            },
            "retrieval_candidates": [
                {
                    "claim_id": "C1",
                    "source_id": "S1",
                    "stage": "rag_chunk",
                    "title": "官方安全说明",
                    "locator": "https://example.test/source",
                    "quote": "来源正文。",
                    "content_hash": "sha256:candidate",
                    "retrieval_reason": "直接覆盖充电场景",
                }
            ],
            "evidence_admissions": [
                {
                    "claim_id": "C1",
                    "source_id": "S1",
                    "content_hash": "sha256:sample",
                    "stage": "rag_chunk",
                    "decision": "direct_evidence",
                    "covered_claim_elements": ["电池充电场景"],
                    "missing_claim_elements": [],
                    "reason": "直接覆盖当前主张。",
                }
            ],
            "forced_evidence_outcomes": {},
            "timeline_events": [{"id": "T1", "claim_id": "C1", "role": "publication"}],
            "timeline_conflicts": [],
            "contradictions": [],
            "red_team_issues": [
                {
                    "id": "RT1",
                    "claim_id": "C1",
                    "category": "missing_evidence",
                    "description": "缺少独立证据。",
                    "severity": "high",
                    "recommended_route": "evidence",
                    "resolution": "blocked",
                    "resolution_reason": "强制补证未产生可用新证据。",
                }
            ],
            "warnings": [],
            "tool_errors": [],
            "full_report": "# TruthForge 考证报告\n\n原始报告内容",
        }

    render_app(
        runner=runner,
        code_root=tmp_path,
        log_dir=tmp_path / "logs",
        reviews_dir=tmp_path / "reviews",
    )


def build_app(tmp_path: Path, calls: list[dict[str, Any]]) -> AppTest:
    snapshot = tmp_path / "data" / "source_snapshots"
    snapshot.mkdir(parents=True)
    (snapshot / "S1.md").write_text("Verified snapshot body\n", encoding="utf-8")
    return AppTest.from_function(render_with_dependencies, args=(tmp_path, calls))


def test_run_renders_review_workbench_and_preserves_result_in_session(tmp_path):
    calls: list[dict[str, Any]] = []
    at = build_app(tmp_path, calls).run()

    at.text_area(key="run_query").input("自定义主张").run()
    at.button(key="run_submit").click().run()

    assert calls[0]["query"] == "自定义主张"
    assert at.session_state["review_result"]["run_id"] == RUN_ID
    assert [item.label for item in at.tabs] == [
        "核查结论",
        "核查链路",
        "证据检查器",
        "运行事件",
        "人工复核",
        "导出",
    ]
    assert at.selectbox(key="inspect_evidence_id").value == "E1"
    assert any("原始报告内容" in item.value for item in at.markdown)


def test_live_model_and_search_are_the_default_ui_configuration(tmp_path):
    calls: list[dict[str, Any]] = []
    at = build_app(tmp_path, calls).run()

    assert at.selectbox(key="run_search").value == "live"
    assert at.checkbox(key="run_fake_model").value is False

    at.text_area(key="run_query").input("自定义主张").run()
    at.button(key="run_submit").click().run()

    assert calls[0]["search_mode"] == "live"
    assert calls[0]["fake_model"] is False


def test_progress_messages_describe_graph_events():
    from app import _progress_update

    assert _progress_update({"event_type": "agent_start", "agent_id": "claim"}, 5) == (
        10,
        "拆解待核查主张",
    )
    assert _progress_update({"event_type": "tool_call", "tool_name": "web_search"}, 25) == (
        25,
        "联网搜索补充来源",
    )
    assert _progress_update(
        {"event_type": "route", "node": "citation_guard", "route_reason": "citation validation passed"},
        90,
    ) == (90, "正在校验最终引用与快照哈希")
    assert _progress_update(
        {"event_type": "agent_end", "agent_id": "verdict", "status": "error"}, 76
    ) == (76, "verdict 执行遇到问题，正在使用安全回退")


def test_review_save_is_separate_from_result_and_exports_are_json(tmp_path):
    calls: list[dict[str, Any]] = []
    at = build_app(tmp_path, calls).run()
    at.text_area(key="run_query").input("自定义主张").run()
    at.button(key="run_submit").click().run()
    original = json.dumps(at.session_state["review_result"], ensure_ascii=False, sort_keys=True)

    at.text_area(key="review_note").input("需要第二个独立来源。").run()
    at.button(key="save_review_decision").click().run()

    review_path = tmp_path / "reviews" / f"{RUN_ID}.json"
    assert review_path.is_file()
    assert json.loads(review_path.read_text(encoding="utf-8"))["decisions"][0]["target_id"] == "C1"
    assert json.dumps(at.session_state["review_result"], ensure_ascii=False, sort_keys=True) == original
    assert json.loads(json.dumps(at.session_state["review_result"], ensure_ascii=False))["run_id"] == RUN_ID
    assert json.loads(json.dumps(at.session_state["review_result"], ensure_ascii=False))["claims"][0]["id"] == "C1"


def test_empty_review_note_does_not_create_annotation_artifact(tmp_path):
    calls: list[dict[str, Any]] = []
    at = build_app(tmp_path, calls).run()
    at.text_area(key="run_query").input("自定义主张").run()
    at.button(key="run_submit").click().run()
    at.button(key="save_review_decision").click().run()

    assert not (tmp_path / "reviews" / f"{RUN_ID}.json").exists()
    assert "复核备注不能为空" in at.error[0].value
