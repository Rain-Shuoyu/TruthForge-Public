"""Evidence ReAct planning agent."""

from __future__ import annotations

from truthforge.agents.base import BaseAgent
from truthforge.models.domain import Claim, EvidenceAction, MemoryHit, RedTeamIssue


class EvidenceAgent(BaseAgent):
    agent_id = "evidence"

    def plan(
        self,
        claim: Claim,
        *,
        has_rag_evidence: bool,
        rag_searched: bool,
        has_web_evidence: bool,
        rag_evidence_sufficient: bool,
        web_calls: int,
        max_web_calls: int,
        forced_evidence_pass: bool,
        forced_web_calls: int,
        max_forced_web_calls: int,
        memory_hits: list[MemoryHit],
        red_team_issues: list[RedTeamIssue],
        prior_web_queries: list[str],
        fake_model: bool,
    ) -> EvidenceAction:
        if not rag_searched:
            action = "rag_search"
            reason = "当前主张尚未检索本地知识库，先查询可追溯资料。"
        elif rag_evidence_sufficient and not any(
            word in claim.text for word in ("今天", "刚刚", "去年", "日期", "时间")
        ):
            action = "finish"
            reason = "本地 RAG 已提供直接且高相关的证据，当前主张无需额外联网搜索。"
        elif forced_evidence_pass and forced_web_calls < max_forced_web_calls:
            action = "web_search"
            reason = "红队要求补充证据，使用一次独立且有界的联网检索预算。"
        elif not has_web_evidence and web_calls < max_web_calls:
            action = "web_search"
            reason = "本地资料不足以覆盖关键条件，需补充独立或条件性证据。"
        else:
            action = "finish"
            reason = "已达到当前检索预算或证据覆盖足以进入下一阶段。"
        verified_hits = [hit for hit in memory_hits if hit.quality_status == "verified"]
        strategy = verified_hits[0].strategy if verified_hits else []
        memory_ids = [hit.memory_id for hit in verified_hits]
        unresolved = [
            issue.description
            for issue in red_team_issues
            if issue.recommended_route == "evidence" and issue.claim_id == claim.id
        ]
        query = f"{claim.text} {' '.join(unresolved[:1])}".strip()
        fixture = {
            "action": action,
            "claim_id": claim.id,
            "query": query,
            "action_reason": reason,
            "memory_strategy_applied": bool(strategy),
            "memory_ids": memory_ids,
        }
        return self._call(
            EvidenceAction,
            {
                "claim": claim.model_dump(),
                "coverage": {
                    "rag": has_rag_evidence,
                    "rag_searched": rag_searched,
                    "web": has_web_evidence,
                    "rag_evidence_sufficient": rag_evidence_sufficient,
                    "forced_evidence_pass": forced_evidence_pass,
                    "forced_web_calls": forced_web_calls,
                    "max_forced_web_calls": max_forced_web_calls,
                    "prior_web_queries": prior_web_queries,
                },
                "red_team_issues": [issue.model_dump() for issue in red_team_issues],
                "memory_strategies": strategy,
                "fixture": fixture if fake_model else None,
            },
            input_refs=[claim.id, *[hit.memory_id for hit in memory_hits]],
        )
