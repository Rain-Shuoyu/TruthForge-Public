"""Red-team challenge agent."""

from __future__ import annotations

from truthforge.agents.base import BaseAgent
from truthforge.agents.reviews import RedTeamOutput
from truthforge.models.domain import Claim, RedTeamIssue, Verdict


class RedTeamAgent(BaseAgent):
    agent_id = "red_team"

    def challenge(
        self, claims: list[Claim], verdict: Verdict, *, fake_model: bool
    ) -> list[RedTeamIssue]:
        issues: list[RedTeamIssue] = []
        for result in verdict.claim_results:
            claim = next(claim for claim in claims if claim.id == result.claim_id)
            if any(token in claim.text for token in ("一定", "必然", "所有", "绝不")):
                issues.append(
                    RedTeamIssue(
                        id=f"RT_{result.claim_id}_condition",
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
                        id=f"RT_{result.claim_id}_evidence",
                        category="missing_evidence",
                        description="当前结论缺少直接、可追溯的关键证据，应优先补充检索。",
                        severity="high",
                        claim_id=claim.id,
                        recommended_route="evidence",
                    )
                )
        if verdict.revision_summary:
            fixture = {"issues": []}
        else:
            fixture = {"issues": [item.model_dump() for item in issues]}
        output = self._call(
            RedTeamOutput,
            {
                "claims": [claim.model_dump() for claim in claims],
                "verdict": verdict.model_dump(),
                "fixture": fixture if fake_model else None,
            },
            input_refs=[result.claim_id for result in verdict.claim_results],
        )
        claim_ids = {claim.id for claim in claims}
        return [item for item in output.issues if item.claim_id in claim_ids or item.claim_id is None]
