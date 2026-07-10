"""Red-team challenge agent."""

from __future__ import annotations

import uuid

from pydantic import BaseModel

from truthforge.agents.base import BaseAgent
from truthforge.models.domain import Claim, RedTeamIssue, Verdict


class _RedTeamReview(BaseModel):
    issue_count: int


class RedTeamAgent(BaseAgent):
    agent_id = "red_team"

    def challenge(
        self, claims: list[Claim], verdict: Verdict, *, fake_model: bool
    ) -> list[RedTeamIssue]:
        issues: list[RedTeamIssue] = []
        if verdict.revision_summary:
            self._call(
                _RedTeamReview,
                {
                    "verdict": verdict.model_dump(),
                    "fixture": {"issue_count": 0} if fake_model else None,
                },
                input_refs=[result.claim_id for result in verdict.claim_results],
            )
            return issues
        for result in verdict.claim_results:
            claim = next(claim for claim in claims if claim.id == result.claim_id)
            if any(token in claim.text for token in ("一定", "必然", "所有", "绝不")):
                issues.append(
                    RedTeamIssue(
                        id=f"RT_{uuid.uuid4().hex[:8]}",
                        category="condition",
                        description="需要明确正规设备、劣质配件、电池老化和高温等适用条件。",
                        severity="high",
                        claim_id=claim.id,
                        recommended_route="verdict",
                    )
                )
            if result.missing_evidence:
                issues.append(
                    RedTeamIssue(
                        id=f"RT_{uuid.uuid4().hex[:8]}",
                        category="missing_evidence",
                        description="当前结论缺少直接、可追溯的关键证据，应优先补充检索。",
                        severity="high",
                        claim_id=claim.id,
                        recommended_route="evidence",
                    )
                )
        self._call(
            _RedTeamReview,
            {
                "verdict": verdict.model_dump(),
                "fixture": {"issue_count": len(issues)} if fake_model else None,
            },
            input_refs=[result.claim_id for result in verdict.claim_results],
        )
        return issues
