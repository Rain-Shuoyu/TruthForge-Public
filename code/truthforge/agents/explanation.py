"""Evidence-bound structured conclusion agent."""

from __future__ import annotations

from truthforge.agents.base import BaseAgent
from truthforge.models.domain import Evidence, ExplanationOutput, KeyConclusion, Verdict


class ExplanationAgent(BaseAgent):
    agent_id = "explanation"

    def write(
        self,
        verdict: Verdict,
        evidence_pool: list[Evidence],
        allowed_evidence_by_claim: dict[str, list[str]],
        *,
        fake_model: bool,
        repair_notes: list[str] | None = None,
    ) -> ExplanationOutput:
        conclusions: list[KeyConclusion] = []
        for index, claim_result in enumerate(verdict.claim_results, start=1):
            evidence_ids = [
                evidence_id
                for evidence_id in claim_result.evidence_ids
                if evidence_id in allowed_evidence_by_claim.get(claim_result.claim_id, [])
            ]
            support_status = (
                "insufficient_evidence"
                if claim_result.label == "缺乏证据"
                else "supported"
                if evidence_ids
                else "insufficient_evidence"
            )
            conclusions.append(
                KeyConclusion(
                    conclusion_id=f"K{index:03d}",
                    claim_id=claim_result.claim_id,
                    text=claim_result.rationale,
                    evidence_ids=evidence_ids,
                    support_status=support_status,
                )
            )
        short_report = f"【结论】{verdict.label}。"
        fixture = {
            "key_conclusions": [item.model_dump() for item in conclusions],
            "limitations": [
                "当前没有足够、可追溯的有效证据支持确定性判断。"
                for item in verdict.claim_results
                if item.label == "缺乏证据"
            ],
            "short_report": short_report,
        }
        return self._call(
            ExplanationOutput,
            {
                "verdict": verdict.model_dump(),
                "evidence": [
                    {
                        "id": item.id,
                        "claim_id": item.claim_id,
                        "quote": item.quote[:320],
                        "status": item.status,
                        "fact_ids": item.fact_ids,
                    }
                    for item in evidence_pool
                ],
                "allowed_evidence_by_claim": allowed_evidence_by_claim,
                "repair_notes": repair_notes or [],
                "fixture": fixture if fake_model else None,
            },
            input_refs=[item.id for item in evidence_pool],
        )
