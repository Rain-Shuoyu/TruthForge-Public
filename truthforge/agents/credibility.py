"""Credibility interpretation agent."""

from __future__ import annotations

from truthforge.agents.base import BaseAgent
from truthforge.models.domain import AgentReview, CredibilityAssessment


class CredibilityAgent(BaseAgent):
    agent_id = "credibility"

    def review(self, assessments: list[CredibilityAssessment], *, fake_model: bool) -> AgentReview:
        high = sum(item.level == "high" for item in assessments)
        fixture = {
            "agent_id": self.agent_id,
            "summary": (
                f"共评估 {len(assessments)} 条证据，其中 {high} 条为高可信来源；"
                "评分由可追溯规则生成。"
            ),
            "affected_claim_ids": [],
        }
        review = self._call(
            AgentReview,
            {
                "assessments": [item.model_dump() for item in assessments],
                "fixture": fixture if fake_model else None,
            },
            input_refs=[item.evidence_id for item in assessments],
        )
        return review.model_copy(update={"agent_id": self.agent_id})
