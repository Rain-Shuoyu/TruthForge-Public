"""Claim decomposition agent."""

from __future__ import annotations

import re

from truthforge.agents.base import BaseAgent
from truthforge.models.domain import Claim, ClaimSet


class ClaimAgent(BaseAgent):
    agent_id = "claim"

    @staticmethod
    def _fixture_requirements(user_query: str) -> list[dict[str, str]]:
        query = user_query.lower()
        if any(term in query for term in ("2023", "旧闻", "今天刚", "转发")):
            return [
                {"text": "原始报道的发生或发布日期", "kind": "required_evidence"},
                {"text": "转发日期与原事件日期的关系", "kind": "condition"},
            ]
        if any(term in query for term in ("二维码", "扫码", "qr")):
            return [
                {"text": "权威反诈或安全资料", "kind": "required_evidence"},
                {"text": "扫描后还需打开链接、输入信息或授权等后续操作", "kind": "condition"},
            ]
        if any(term in query for term in ("损坏", "鼓包")) and "电池" in query:
            return [
                {"text": "权威电池安全资料", "kind": "required_evidence"},
                {"text": "损坏或鼓包电池的处置要求", "kind": "condition"},
            ]
        if any(term in query for term in ("100%", "充满", "停止", "管理充电")):
            return [
                {"text": "厂商充电管理资料", "kind": "required_evidence"},
                {"text": "充满后的充电控制或使用条件", "kind": "condition"},
            ]
        if any(term in query for term in ("电池", "充电", "爆炸", "起火")):
            return [
                {"text": "厂商充电管理资料", "kind": "required_evidence"},
                {"text": "过热、损坏或非合规充电条件下的风险资料", "kind": "condition"},
            ]
        return [
            {"text": "可追溯的直接资料", "kind": "required_evidence"},
            {"text": "当前主张的关键机制或条件", "kind": "condition"},
        ]

    @staticmethod
    def _bounded_requirements(claim: Claim):
        evidence = [
            requirement
            for requirement in claim.requirements
            if requirement.kind == "required_evidence"
        ][:2]
        conditions = [
            requirement
            for requirement in claim.requirements
            if requirement.kind == "condition"
        ][:3]
        return [*evidence, *conditions]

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
                    "requirements": self._fixture_requirements(user_query),
                }
            ]
        }
        result = self._call(
            ClaimSet,
            {"user_query": user_query, "fixture": fixture if fake_model else None},
            input_refs=["user_query"],
        )
        return ClaimSet(
            claims=[
                Claim(
                    id=f"C{index}",
                    text=claim.text,
                    claim_type=claim.claim_type,
                    priority=claim.priority,
                    requirements=[
                        requirement.model_copy(update={"id": ""})
                        for requirement in self._bounded_requirements(claim)
                    ],
                )
                for index, claim in enumerate(result.claims[:3], start=1)
            ]
        )
