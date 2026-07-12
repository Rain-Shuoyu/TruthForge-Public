"""Single-pass baseline used only for ablation comparisons."""

from __future__ import annotations

from truthforge.agents.base import BaseAgent
from truthforge.models.domain import Evidence, Verdict
from truthforge.services.confidence import calculate_claim_confidence


class BaselineAgent(BaseAgent):
    agent_id = "baseline"

    def decide(
        self,
        query: str,
        evidence_pool: list[Evidence],
        assessments,
        *,
        fake_model: bool,
    ) -> Verdict:
        claim_id = "C1"
        valid_evidence = [item for item in evidence_pool if item.status == "valid"]
        evidence_ids = [item.id for item in valid_evidence]
        fact_ids = {fact_id for item in valid_evidence for fact_id in item.fact_ids}
        confidence = calculate_claim_confidence(claim_id, valid_evidence, assessments)
        has_against = any(item.stance == "against" for item in valid_evidence)
        is_absolute = any(
            token in query for token in ("一定", "必然", "所有", "绝不", "自动转走")
        )
        is_old_news_repost = {"F_TIME_01", "F_TIME_02", "F_TIME_03"} <= fact_ids
        is_damaged_battery_denial = "损坏" in query and "没有问题" in query
        is_charge_management_claim = (
            ("100%" in query or "充满" in query)
            and any(token in query for token in ("停止", "管理"))
        )
        if not valid_evidence:
            label = "缺乏证据"
            rationale = "固定预检索未获得足够、可追溯证据。"
            missing = ["缺少可追溯证据"]
        elif is_old_news_repost:
            label = "基本不实"
            rationale = "固定预检索的日期资料显示报道为旧闻，转发日期不能证明今天发生。"
            missing = []
        elif is_damaged_battery_denial and {"F03", "F04"} & fact_ids:
            label = "虚假信息"
            rationale = "固定预检索安全资料要求损坏电池停止使用。"
            missing = []
        elif is_charge_management_claim and {"F01", "F02"} & fact_ids:
            label = "基本真实"
            rationale = "固定预检索资料显示正常设备充满后通常会停止或管理充电。"
            missing = []
        elif is_absolute and (has_against or {"F01", "F02", "F_QR_01", "F_QR_02"} & fact_ids):
            label = "误导性表述"
            rationale = "固定预检索证据表明危害或风险取决于条件，不能支持绝对化结论。"
            missing = []
        elif has_against:
            label = "基本不实"
            rationale = "固定预检索证据与该主张相反。"
            missing = []
        else:
            label = "部分真实"
            rationale = "固定预检索证据提供有限支持。"
            missing = []
        fixture = {
            "label": label,
            "confidence": confidence,
            "reasoning_summary": "单 Agent 基线基于固定预检索证据一次性输出。",
            "claim_results": [
                {
                    "claim_id": claim_id,
                    "label": label,
                    "confidence": confidence,
                    "rationale": rationale,
                    "evidence_ids": evidence_ids,
                    "missing_evidence": missing,
                }
            ],
            "unresolved_claim_ids": [claim_id] if missing else [],
            "revision_summary": None,
        }
        return self._call(
            Verdict,
            {
                "query": query,
                "evidence": [item.model_dump() for item in evidence_pool],
                "fixture": fixture if fake_model else None,
            },
            input_refs=evidence_ids,
        )
