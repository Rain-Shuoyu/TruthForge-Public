"""Read-only review-packet assembly and reviewer annotation persistence."""

from __future__ import annotations

import hashlib
import json
import re
import uuid
from pathlib import Path
from typing import Any

from truthforge.models.domain import ReviewDecision

_PACKET_SCHEMA_VERSION = "review-packet-v1"
_REVIEW_SCHEMA_VERSION = "review-decisions-v1"
_APPROVED_SNAPSHOT_DIRS = (Path("data/source_snapshots"), Path("data/runtime/live_snapshots"))
_REDACTED_KEY = re.compile(r"(api[_-]?key|authorization|token|secret)", re.IGNORECASE)


def read_run_events(log_dir: Path, run_id: str) -> list[dict[str, Any]]:
    if not _is_uuid(run_id):
        return []
    path = log_dir / f"{run_id}.jsonl"
    if not path.is_file():
        return []
    events: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            value = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict) and value.get("run_id") == run_id:
            events.append(value)
    return events


def build_review_packet(result: dict[str, Any], events: list[dict[str, Any]]) -> dict[str, Any]:
    sources = result.get("sources", {})
    evidence_rows = []
    for evidence in result.get("evidence_pool", []):
        source = sources.get(evidence.get("source_id"), {})
        evidence_rows.append(
            {
                "evidence": evidence,
                "source": _source_summary(source),
                "citation_allowed": evidence.get("id")
                in result.get("allowed_evidence_by_claim", {}).get(evidence.get("claim_id"), []),
            }
        )
    return {
        "schema_version": _PACKET_SCHEMA_VERSION,
        "run": {
            key: result.get(key)
            for key in ("run_id", "thread_id", "user_query", "run_options", "status")
        },
        "claims": result.get("claims", []),
        "verdict": result.get("final_verdict", {}),
        "key_conclusions": result.get("key_conclusions", []),
        "citation": {
            "passed": result.get("citation_guard_passed", False),
            "errors": result.get("citation_errors", []),
            "allowed_evidence_by_claim": result.get("allowed_evidence_by_claim", {}),
            "meaning": "通过仅表示最终引用合法且快照可验证，不表示已检索到相关证据。",
        },
        "retrieval": {
            "outcomes": result.get("retrieval_outcomes", {}),
            "forced_outcomes": result.get("forced_evidence_outcomes", {}),
            "candidates": result.get("retrieval_candidates", []),
            "semantic_admissions": result.get("evidence_admissions", []),
            "meaning": "候选材料必须通过与主张、来源、内容和阶段绑定的语义准入，才可进入证据池。候选记录仅供审计，不能作为引用。",
        },
        "evidence": evidence_rows,
        "timeline_events": result.get("timeline_events", []),
        "timeline_conflicts": result.get("timeline_conflicts", []),
        "contradictions": result.get("contradictions", []),
        "red_team_issues": result.get("red_team_issues", []),
        "evidence_actions": result.get("evidence_actions", []),
        "agent_reviews": result.get("agent_reviews", []),
        "warnings": result.get("warnings", []),
        "tool_errors": result.get("tool_errors", []),
        "events": _redact(events),
    }


def safe_snapshot_text(code_root: Path, source: dict[str, Any]) -> str | None:
    snapshot_path = source.get("snapshot_path")
    content_hash = source.get("content_hash")
    if source.get("snapshot_status") != "stored" or not snapshot_path or not content_hash:
        return None
    try:
        relative_path = Path(str(snapshot_path))
        resolved = (code_root / relative_path).resolve(strict=True)
    except (OSError, ValueError):
        return None
    approved_roots = [(code_root / directory).resolve() for directory in _APPROVED_SNAPSHOT_DIRS]
    if not any(resolved == root or root in resolved.parents for root in approved_roots):
        return None
    digest = hashlib.sha256(resolved.read_bytes()).hexdigest()
    if content_hash != f"sha256:{digest}":
        return None
    return resolved.read_text(encoding="utf-8")


def save_review_decisions(
    reviews_dir: Path, run_id: str, decisions: list[ReviewDecision]
) -> Path:
    if not _is_uuid(run_id):
        raise ValueError("run_id must be a UUID")
    if any(decision.run_id != run_id for decision in decisions):
        raise ValueError("review decision run_id does not match artifact run_id")
    reviews_dir.mkdir(parents=True, exist_ok=True)
    path = reviews_dir / f"{run_id}.json"
    payload = {
        "schema_version": _REVIEW_SCHEMA_VERSION,
        "run_id": run_id,
        "decisions": [decision.model_dump(mode="json") for decision in decisions],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_review_decisions(reviews_dir: Path, run_id: str) -> list[ReviewDecision]:
    if not _is_uuid(run_id):
        return []
    path = reviews_dir / f"{run_id}.json"
    if not path.is_file():
        return []
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    if payload.get("run_id") != run_id:
        return []
    decisions: list[ReviewDecision] = []
    for item in payload.get("decisions", []):
        try:
            decision = ReviewDecision.model_validate(item)
        except (TypeError, ValueError):
            continue
        if decision.run_id == run_id:
            decisions.append(decision)
    return decisions


def _redact(value: Any) -> Any:
    if isinstance(value, dict):
        return {
            key: "[REDACTED]" if _REDACTED_KEY.search(key) else _redact(item)
            for key, item in value.items()
        }
    if isinstance(value, list):
        return [_redact(item) for item in value]
    return value


def _source_summary(source: object) -> dict[str, Any]:
    if not isinstance(source, dict):
        return {}
    keys = (
        "id",
        "title",
        "locator",
        "publisher",
        "source_type",
        "published_at",
        "canonical_source_id",
        "independence_group",
        "relationships",
        "temporal_observations",
        "content_hash",
        "snapshot_path",
        "snapshot_status",
        "access_status",
    )
    return {key: source.get(key) for key in keys}


def _is_uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
    except (TypeError, ValueError):
        return False
    return True
