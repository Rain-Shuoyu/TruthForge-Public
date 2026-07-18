"""Rule-based validation for evidence-backed report conclusions."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from truthforge.models.domain import (
    CitationGuardResult,
    CitationIssue,
    Evidence,
    KeyConclusion,
    Source,
)
from truthforge.services.live_snapshot_store import text_content_hash
from truthforge.services.source_manifest import SourceManifest, load_source_manifest
from truthforge.tools.rag import RagTool


class CitationGuard:
    def __init__(self, code_root: Path | None = None) -> None:
        self.code_root = code_root.resolve() if code_root is not None else None
        self._manifest: SourceManifest | None = None

    def _snapshot_path(self, source: Source) -> Path | None:
        if self.code_root is None or not source.snapshot_path or not source.content_hash:
            return None
        try:
            path = (self.code_root / source.snapshot_path).resolve(strict=True)
        except (OSError, ValueError):
            return None
        approved_roots = (
            (self.code_root / "data" / "source_snapshots").resolve(),
            (self.code_root / "data" / "runtime" / "live_snapshots").resolve(),
        )
        if not path.is_file() or not any(path.is_relative_to(root) for root in approved_roots):
            return None
        return path

    def _snapshot_matches(self, source: Source) -> bool:
        path = self._snapshot_path(source)
        return path is not None and source.content_hash == f"sha256:{hashlib.sha256(path.read_bytes()).hexdigest()}"

    @staticmethod
    def _quote_hash(evidence: Evidence) -> str:
        return f"sha256:{hashlib.sha256(evidence.quote.encode('utf-8')).hexdigest()}"

    def _manifest_source(self, source: Source):
        if self.code_root is None:
            return None
        if self._manifest is None:
            self._manifest = load_source_manifest(self.code_root)
        return self._manifest.entries.get(source.id)

    def _rag_chunk_matches_snapshot(self, evidence: Evidence, source: Source) -> bool:
        entry = self._manifest_source(source)
        if (
            entry is None
            or not evidence.chunk_id
            or source.snapshot_path != entry.snapshot_path
            or source.content_hash != entry.content_hash
        ):
            return False
        prefix = f"{entry.source_id}_CHUNK_"
        if not evidence.chunk_id.startswith(prefix):
            return False
        try:
            index = int(evidence.chunk_id.removeprefix(prefix))
        except ValueError:
            return False
        try:
            chunks = RagTool._chunks(
                RagTool._retrievable_text(
                    self._manifest.snapshot_file(entry).read_text(encoding="utf-8")
                )
            )
        except (OSError, ValueError):
            return False
        return 1 <= index <= len(chunks) and evidence.quote == chunks[index - 1]

    def _evidence_matches_snapshot(self, evidence: Evidence, source: Source) -> bool:
        quote_hash = self._quote_hash(evidence)
        if evidence.content_hash != quote_hash:
            return False
        if evidence.extraction_method == "text_extract":
            return source.content_hash == text_content_hash(evidence.quote)
        if evidence.extraction_method == "rag":
            return self._rag_chunk_matches_snapshot(evidence, source)
        return False

    @staticmethod
    def _canonical_text(value: str) -> str:
        return re.sub(r"\s+", " ", value).strip().casefold()

    def _requirement_supports_match_evidence(self, evidence: Evidence) -> bool:
        admission = evidence.semantic_admission
        if admission is None:
            return False
        support_ids = [support.requirement_id for support in admission.requirement_supports]
        return (
            len(support_ids) == len(set(support_ids))
            and admission.covered_requirement_ids == support_ids
            and all(
                self._canonical_text(support.anchor) in self._canonical_text(evidence.quote)
                for support in admission.requirement_supports
            )
        )

    @staticmethod
    def _expected_stage(evidence: Evidence) -> str | None:
        return {
            "rag": "rag_chunk",
            "text_extract": "web_body",
        }.get(evidence.extraction_method)

    def _semantic_admission_matches(self, evidence: Evidence) -> bool:
        admission = evidence.semantic_admission
        if admission is None:
            return True
        expected_stage = self._expected_stage(evidence)
        return (
            expected_stage is not None
            and admission.is_registrable
            and admission.claim_id == evidence.claim_id
            and admission.source_id == evidence.source_id
            and admission.content_hash == evidence.content_hash
            and admission.stage == expected_stage
            and self._requirement_supports_match_evidence(evidence)
        )

    def is_citeable(self, evidence: Evidence, source: Source | None, claim_id: str) -> bool:
        expected_stage = self._expected_stage(evidence)
        return (
            expected_stage is not None
            and evidence.claim_id == claim_id
            and evidence.status == "valid"
            and self._semantic_admission_matches(evidence)
            and source is not None
            and source.snapshot_status == "stored"
            and self._snapshot_matches(source)
            and self._evidence_matches_snapshot(evidence, source)
        )

    def allowed_evidence_by_claim(
        self, evidence_pool: list[Evidence], sources: dict[str, Source]
    ) -> dict[str, list[str]]:
        claim_ids = {item.claim_id for item in evidence_pool}
        return {
            claim_id: [
                item.id
                for item in evidence_pool
                if self.is_citeable(item, sources.get(item.source_id), claim_id)
            ]
            for claim_id in claim_ids
        }

    def _failure_code(self, evidence: Evidence, source: Source) -> str:
        if not self._semantic_admission_matches(evidence):
            return "semantic_admission_failed"
        if source.snapshot_status != "stored" or not source.snapshot_path or not source.content_hash:
            return "missing_snapshot"
        if self._snapshot_path(source) is None:
            return "snapshot_path_invalid"
        if not self._snapshot_matches(source):
            return "snapshot_hash_mismatch"
        if evidence.content_hash != self._quote_hash(evidence):
            return "evidence_content_hash_mismatch"
        if evidence.extraction_method == "rag" and not self._rag_chunk_matches_snapshot(evidence, source):
            return "rag_chunk_mismatch"
        if evidence.extraction_method == "text_extract" and not self._evidence_matches_snapshot(
            evidence, source
        ):
            return "evidence_snapshot_content_mismatch"
        if evidence.status == "snippet_only":
            return "snippet_only"
        return "invalid_evidence"

    def validate(
        self,
        conclusions: list[KeyConclusion],
        evidence_pool: list[Evidence],
        sources: dict[str, Source],
        *,
        required_evidence_claim_ids: set[str] | None = None,
        expected_claim_ids: set[str] | None = None,
    ) -> CitationGuardResult:
        required_evidence_claim_ids = required_evidence_claim_ids or set()
        expected_claim_ids = expected_claim_ids or set()
        evidence_by_id = {item.id: item for item in evidence_pool}
        allowed = self.allowed_evidence_by_claim(evidence_pool, sources)
        issues: list[CitationIssue] = []
        downgraded: list[str] = []
        conclusion_counts: dict[str, int] = {}
        for conclusion in conclusions:
            conclusion_counts[conclusion.claim_id] = conclusion_counts.get(conclusion.claim_id, 0) + 1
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
                if not self.is_citeable(evidence, source, conclusion.claim_id):
                    issues.append(
                        CitationIssue(
                            code=self._failure_code(evidence, source),
                            conclusion_id=conclusion.conclusion_id,
                            claim_id=conclusion.claim_id,
                            evidence_id=evidence_id,
                            message=f"Evidence {evidence_id} is not eligible for a final citation.",
                        )
                    )
                    continue
                valid_ids.append(evidence_id)
            for excerpt in conclusion.evidence_excerpts:
                evidence = evidence_by_id.get(excerpt.evidence_id)
                if (
                    excerpt.evidence_id not in valid_ids
                    or evidence is None
                    or evidence.claim_id != conclusion.claim_id
                    or excerpt.text not in evidence.quote
                ):
                    issues.append(
                        CitationIssue(
                            code="invalid_evidence_excerpt",
                            conclusion_id=conclusion.conclusion_id,
                            claim_id=conclusion.claim_id,
                            evidence_id=excerpt.evidence_id,
                            message=(
                                "An evidence excerpt must belong to a valid final citation "
                                "and match its registered quote exactly."
                            ),
                        )
                    )
                    downgraded.append(conclusion.claim_id)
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
        for claim_id in expected_claim_ids:
            count = conclusion_counts.get(claim_id, 0)
            if count == 1:
                continue
            issues.append(
                CitationIssue(
                    code="conclusion_cardinality_mismatch",
                    claim_id=claim_id,
                    message="Each verdict claim must have exactly one conclusion.",
                )
            )
            downgraded.append(claim_id)
        return CitationGuardResult(
            passed=not issues,
            issues=issues,
            allowed_evidence_by_claim=allowed,
            downgraded_claim_ids=sorted(set(downgraded)),
        )
