"""Rule-based validation for evidence-backed report conclusions."""

from __future__ import annotations

from pathlib import Path

from truthforge.models.domain import (
    CitationGuardResult,
    CitationIssue,
    Evidence,
    KeyConclusion,
    Source,
)


class CitationGuard:
    def __init__(self, code_root: Path | None = None) -> None:
        self.code_root = code_root

    def _snapshot_matches(self, source: Source) -> bool:
        if self.code_root is None or not source.snapshot_path or not source.content_hash:
            return True
        path = self.code_root / source.snapshot_path
        if not path.is_file():
            return False
        import hashlib

        return source.content_hash == f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"

    def validate(
        self,
        conclusions: list[KeyConclusion],
        evidence_pool: list[Evidence],
        sources: dict[str, Source],
        *,
        required_evidence_claim_ids: set[str] | None = None,
    ) -> CitationGuardResult:
        required_evidence_claim_ids = required_evidence_claim_ids or set()
        evidence_by_id = {item.id: item for item in evidence_pool}
        allowed = {
            claim_id: [
                item.id
                for item in evidence_pool
                if item.claim_id == claim_id
                and item.status == "valid"
                and item.source_id in sources
                and sources[item.source_id].snapshot_status == "stored"
            ]
            for claim_id in {item.claim_id for item in evidence_pool}
        }
        issues: list[CitationIssue] = []
        downgraded: list[str] = []
        for conclusion in conclusions:
            valid_ids: list[str] = []
            for evidence_id in conclusion.evidence_ids:
                evidence = evidence_by_id.get(evidence_id)
                if evidence is None:
                    issues.append(
                        CitationIssue(
                            code="unknown_evidence",
                            conclusion_id=conclusion.conclusion_id,
                            claim_id=conclusion.claim_id,
                            evidence_id=evidence_id,
                            message=f"Evidence ID {evidence_id} is not registered.",
                        )
                    )
                    continue
                if evidence.source_id not in sources:
                    issues.append(
                        CitationIssue(
                            code="unknown_source",
                            conclusion_id=conclusion.conclusion_id,
                            claim_id=conclusion.claim_id,
                            evidence_id=evidence_id,
                            message=f"Evidence {evidence_id} references an unknown source.",
                        )
                    )
                    continue
                if evidence.claim_id != conclusion.claim_id:
                    issues.append(
                        CitationIssue(
                            code="claim_mismatch",
                            conclusion_id=conclusion.conclusion_id,
                            claim_id=conclusion.claim_id,
                            evidence_id=evidence_id,
                            message=f"Evidence {evidence_id} belongs to {evidence.claim_id}, not this claim.",
                        )
                    )
                    continue
                if evidence.status in {"invalid", "withdrawn"}:
                    issues.append(
                        CitationIssue(
                            code="invalid_evidence",
                            conclusion_id=conclusion.conclusion_id,
                            claim_id=conclusion.claim_id,
                            evidence_id=evidence_id,
                            message=f"Evidence {evidence_id} has status {evidence.status}.",
                        )
                    )
                    continue
                source = sources[evidence.source_id]
                if source.snapshot_status != "stored" or not self._snapshot_matches(source):
                    issues.append(
                        CitationIssue(
                            code="missing_snapshot"
                            if source.snapshot_status != "stored"
                            else "snapshot_hash_mismatch",
                            conclusion_id=conclusion.conclusion_id,
                            claim_id=conclusion.claim_id,
                            evidence_id=evidence_id,
                            message=f"Source {source.id} has no valid stored snapshot.",
                        )
                    )
                    continue
                if evidence.status == "snippet_only":
                    issues.append(
                        CitationIssue(
                            code="snippet_only",
                            conclusion_id=conclusion.conclusion_id,
                            claim_id=conclusion.claim_id,
                            evidence_id=evidence_id,
                            message=f"Evidence {evidence_id} is only a search snippet.",
                        )
                    )
                    continue
                valid_ids.append(evidence_id)
            if conclusion.support_status == "insufficient_evidence":
                if conclusion.claim_id in required_evidence_claim_ids:
                    issues.append(
                        CitationIssue(
                            code="unsupported_conclusion",
                            conclusion_id=conclusion.conclusion_id,
                            claim_id=conclusion.claim_id,
                            message="A decisive verdict cannot be rendered without valid evidence.",
                        )
                    )
                    downgraded.append(conclusion.claim_id)
                continue
            if not valid_ids:
                issues.append(
                    CitationIssue(
                        code="unsupported_conclusion",
                        conclusion_id=conclusion.conclusion_id,
                        claim_id=conclusion.claim_id,
                        message="A supported conclusion needs at least one valid evidence ID.",
                    )
                )
                downgraded.append(conclusion.claim_id)
        return CitationGuardResult(
            passed=not issues,
            issues=issues,
            allowed_evidence_by_claim=allowed,
            downgraded_claim_ids=sorted(set(downgraded)),
        )
