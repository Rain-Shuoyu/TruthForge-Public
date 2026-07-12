"""Timeline interpretation agent."""

from __future__ import annotations

from truthforge.agents.base import BaseAgent
from truthforge.models.domain import AgentReview, TimelineConflict, TimelineEvent


class TimelineAgent(BaseAgent):
    agent_id = "timeline"

    def review(
        self,
        events: list[TimelineEvent],
        conflicts: list[TimelineConflict],
        *,
        fake_model: bool,
    ) -> AgentReview:
        fixture = {
            "agent_id": self.agent_id,
            "summary": (
                f"识别到 {len(events)} 个时间线事件和 {len(conflicts)} 个明确冲突；"
                "缺失日期仅标记为未知，不据此推断冲突。"
            ),
            "affected_claim_ids": sorted({item.claim_id for item in conflicts}),
        }
        review = self._call(
            AgentReview,
            {
                "events": [item.model_dump() for item in events],
                "conflicts": [item.model_dump() for item in conflicts],
                "fixture": fixture if fake_model else None,
            },
            input_refs=[item.id for item in events],
        )
        return review.model_copy(update={"agent_id": self.agent_id})
