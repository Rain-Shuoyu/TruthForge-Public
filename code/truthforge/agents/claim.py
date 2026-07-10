"""Claim decomposition agent."""

from __future__ import annotations

import re

from truthforge.agents.base import BaseAgent
from truthforge.models.domain import ClaimSet


class ClaimAgent(BaseAgent):
    agent_id = "claim"

    def run(self, user_query: str, *, fake_model: bool) -> ClaimSet:
        fixture = {
            "claims": [
                {
                    "id": "C1",
                    "text": user_query.rstrip("？?。."),
                    "claim_type": "因果判断"
                    if re.search(r"一定|必然|导致|会", user_query)
                    else "事实判断",
                    "priority": "high",
                    "required_evidence": ["权威资料", "适用条件", "相关事故或反例"],
                    "conditions": ["需要区分正常使用与异常使用条件"],
                }
            ]
        }
        return self._call(
            ClaimSet,
            {"user_query": user_query, "fixture": fixture if fake_model else None},
            input_refs=["user_query"],
        )
