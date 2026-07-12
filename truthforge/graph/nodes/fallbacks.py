"""Shared graph node fallbacks."""

from __future__ import annotations

from truthforge.models.domain import Claim, ClaimVerdict, Verdict


def fallback_verdict(claims: list[Claim]) -> Verdict:
    claim_results = [
        ClaimVerdict(
            claim_id=claim.id,
            label="缺乏证据",
            confidence=0.15,
            rationale="模型裁决不可用，当前无法基于可追溯证据给出确定性判断。",
            missing_evidence=["模型裁决不可用"],
        )
        for claim in claims
    ]
    return Verdict(
        label="缺乏证据",
        confidence=0.15,
        reasoning_summary="模型裁决不可用，输出受限为证据不足。",
        claim_results=claim_results,
        unresolved_claim_ids=[item.claim_id for item in claim_results],
    )
