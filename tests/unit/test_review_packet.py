import hashlib
import json
import uuid

import pytest

from truthforge.models import ReviewDecision
from truthforge.services.review_packet import (
    build_review_packet,
    load_review_decisions,
    read_run_events,
    safe_snapshot_text,
    save_review_decisions,
)

RUN_ID = str(uuid.uuid4())


def result():
    return {
        "run_id": RUN_ID,
        "thread_id": f"thread_{RUN_ID}",
        "user_query": "待核查主张",
        "run_options": {"fake_model": True},
        "status": "completed",
        "claims": [{"id": "C1", "text": "待核查主张"}],
        "final_verdict": {"label": "误导性表述", "claim_results": []},
        "key_conclusions": [{"conclusion_id": "K1", "claim_id": "C1", "text": "结论"}],
        "citation_guard_passed": True,
        "citation_errors": [],
        "retrieval_outcomes": {
            "C1": {
                "last_attempt": {
                    "action": "web_search",
                    "status": "empty",
                    "error_code": "no_topical_match",
                    "forced": True,
                }
            }
        },
        "forced_evidence_outcomes": {"C1": "no_topical_match"},
        "retrieval_candidates": [
            {
                "claim_id": "C1",
                "source_id": "S1",
                "stage": "web_candidate",
                "title": "受控来源",
                "locator": "https://example.test/source",
                "quote": "候选摘要",
                "content_hash": "sha256:candidate",
            }
        ],
        "evidence_admissions": [
            {
                "claim_id": "C1",
                "source_id": "S1",
                "content_hash": "sha256:sample",
                "stage": "rag_chunk",
                "decision": "direct_evidence",
                "reason": "直接覆盖当前主张。",
            }
        ],
        "allowed_evidence_by_claim": {"C1": ["E1"]},
        "evidence_pool": [
            {
                "id": "E1",
                "claim_id": "C1",
                "source_id": "S1",
                "quote": "来源正文",
                "status": "valid",
            }
        ],
        "sources": {
            "S1": {
                "id": "S1",
                "title": "受控来源",
                "snapshot_status": "stored",
                "snapshot_path": "data/source_snapshots/S1.md",
                "content_hash": "sha256:sample",
                "relationships": [{"relation": "original"}],
                "temporal_observations": [{"id": "T1", "role": "publication"}],
            }
        },
        "timeline_events": [{"id": "T1", "claim_id": "C1"}],
        "timeline_conflicts": [],
        "contradictions": [],
        "red_team_issues": [],
        "evidence_actions": [{"claim_id": "C1", "action": "rag_search"}],
        "agent_reviews": [],
        "warnings": [],
        "tool_errors": [],
    }


def decision():
    return ReviewDecision(
        id=str(uuid.uuid4()),
        run_id=RUN_ID,
        target_type="evidence",
        target_id="E1",
        decision="needs_evidence",
        note="需要补充独立来源。",
    )


def test_packet_joins_evidence_source_and_redacts_event_secrets():
    packet = build_review_packet(
        result(), [{"run_id": RUN_ID, "token": "sensitive", "node": "evidence"}]
    )

    row = packet["evidence"][0]
    assert row["evidence"]["id"] == "E1"
    assert row["source"]["relationships"] == [{"relation": "original"}]
    assert row["source"]["temporal_observations"] == [{"id": "T1", "role": "publication"}]
    assert row["citation_allowed"] is True
    assert packet["citation"]["meaning"] == "通过仅表示最终引用合法且快照可验证，不表示已检索到相关证据。"
    assert packet["retrieval"]["outcomes"]["C1"]["last_attempt"]["error_code"] == "no_topical_match"
    assert packet["retrieval"]["forced_outcomes"] == {"C1": "no_topical_match"}
    assert packet["retrieval"]["semantic_admissions"][0]["decision"] == "direct_evidence"
    assert packet["retrieval"]["candidates"] == result()["retrieval_candidates"]
    assert "候选记录仅供审计" in packet["retrieval"]["meaning"]
    assert packet["events"][0]["token"] == "[REDACTED]"


def test_read_run_events_ignores_malformed_lines_and_invalid_run_id(tmp_path):
    path = tmp_path / f"{RUN_ID}.jsonl"
    path.write_text(
        "\n".join(
            [
                json.dumps({"run_id": RUN_ID, "node": "evidence"}),
                "not json",
                json.dumps({"run_id": str(uuid.uuid4()), "node": "other"}),
            ]
        ),
        encoding="utf-8",
    )

    assert read_run_events(tmp_path, RUN_ID) == [{"run_id": RUN_ID, "node": "evidence"}]
    assert read_run_events(tmp_path, "../../secrets") == []


def test_safe_snapshot_text_requires_approved_path_and_matching_hash(tmp_path):
    snapshot_dir = tmp_path / "data" / "source_snapshots"
    snapshot_dir.mkdir(parents=True)
    snapshot = snapshot_dir / "S1.md"
    snapshot.write_text("trusted\n", encoding="utf-8")
    source = {
        "snapshot_status": "stored",
        "snapshot_path": "data/source_snapshots/S1.md",
        "content_hash": f"sha256:{hashlib.sha256(snapshot.read_bytes()).hexdigest()}",
    }

    assert safe_snapshot_text(tmp_path, source) == "trusted\n"
    assert safe_snapshot_text(tmp_path, {**source, "content_hash": "sha256:mismatch"}) is None
    assert safe_snapshot_text(tmp_path, {**source, "snapshot_path": "../outside.md"}) is None


def test_review_decisions_save_independently_and_reject_mismatched_run_id(tmp_path):
    review = decision()
    saved = save_review_decisions(tmp_path, RUN_ID, [review])

    assert saved == tmp_path / f"{RUN_ID}.json"
    assert load_review_decisions(tmp_path, RUN_ID) == [review]
    with pytest.raises(ValueError, match="does not match"):
        save_review_decisions(
            tmp_path,
            RUN_ID,
            [review.model_copy(update={"run_id": str(uuid.uuid4())})],
        )
