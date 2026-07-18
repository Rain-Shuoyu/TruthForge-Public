"""Independent verification of atomic requirement support anchors."""

from __future__ import annotations

from truthforge.agents.base import BaseAgent
from truthforge.models.domain import (
    Claim,
    RequirementSupport,
    RequirementSupportVerification,
    ToolItem,
)


class RequirementSupportAgent(BaseAgent):
    agent_id = "requirement_support"

    def verify(
        self,
        claim: Claim,
        item: ToolItem,
        support: RequirementSupport,
        *,
        fake_model: bool,
    ) -> RequirementSupportVerification:
        requirement = next(
            (item for item in claim.requirements if item.id == support.requirement_id), None
        )
        if requirement is None:
            raise ValueError("Requirement support references an unknown requirement")
        fixture = (
            {
                "claim_id": claim.id,
                "source_id": item.source.id,
                "content_hash": item.content_hash,
                "requirement_id": requirement.id,
                "anchor": support.anchor,
                "supported": True,
                "reason": "锚点位于当前材料中，并满足离线场景的确定性来源与主题约束。",
            }
            if fake_model
            else None
        )
        return self._call(
            RequirementSupportVerification,
            {
                "claim": claim.model_dump(),
                "requirement": requirement.model_dump(),
                "candidate": {
                    "source_id": item.source.id,
                    "source_type": item.source.source_type,
                    "is_original": item.source.is_original,
                    "canonical_source_id": item.source.canonical_source_id,
                    "text": item.quote,
                    "content_hash": item.content_hash,
                },
                "support": support.model_dump(),
                "fixture": fixture,
            },
            input_refs=[claim.id, item.source.id, requirement.id],
        )
