"""Contradiction analysis agent."""

from __future__ import annotations

import uuid

from truthforge.agents.base import BaseAgent
from truthforge.models.domain import AgentReview, Claim, Contradiction, Evidence


class ContradictionAgent(BaseAgent):
    agent_id = "contradiction"

    def analyze(
        self, claims: list[Claim], evidence_pool: list[Evidence], *, fake_model: bool
    ) -> tuple[list[Contradiction], AgentReview]:
        contradictions: list[Contradiction] = []
        for claim in claims:
            absolute = any(word in claim.text for word in ("一定", "必然", "所有", "绝不"))
            related = [evidence.id for evidence in evidence_pool if evidence.claim_id == claim.id]
            if absolute and related:
                contradictions.append(
                    Contradiction(
                        id=f"X_{uuid.uuid4().hex[:8]}",
                        claim_id=claim.id,
                        contradiction_type="绝对化表达",
                        description="主张使用绝对化措辞，但现有证据表明风险受设备状态、配件和环境条件影响。",
                        related_evidence_ids=related,
                        severity="high",
                    )
                )
        # A model call makes the role independently auditable, while the returned findings remain deterministic.
        review = self._call(
            AgentReview,
            {
                "claims": [claim.model_dump() for claim in claims],
                "evidence_ids": [item.id for item in evidence_pool],
                "fixture": {
                    "agent_id": self.agent_id,
                    "summary": (
                        f"识别到 {len(contradictions)} 项逻辑或表达矛盾，"
                        "需要避免从条件性风险推导绝对结论。"
                    ),
                    "affected_claim_ids": [item.claim_id for item in contradictions],
                }
                if fake_model
                else None,
            },
            input_refs=[claim.id for claim in claims] + [item.id for item in evidence_pool],
        )
        return contradictions, review
