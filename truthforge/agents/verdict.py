"""Verdict agent with evidence-bound deterministic fallback."""

from __future__ import annotations

from truthforge.agents.base import BaseAgent
from truthforge.models.domain import (
    AgentReview,
    Claim,
    ClaimVerdict,
    Contradiction,
    CredibilityAssessment,
    Evidence,
    RedTeamIssue,
    TimelineConflict,
    Verdict,
)
from truthforge.services.confidence import calculate_claim_confidence


class VerdictAgent(BaseAgent):
    agent_id = "verdict"

    def decide(
        self,
        claims: list[Claim],
        evidence_pool: list[Evidence],
        assessments: list[CredibilityAssessment],
        contradictions: list[Contradiction],
        timeline_conflicts: list[TimelineConflict],
        agent_reviews: list[AgentReview],
        red_team_issues: list[RedTeamIssue],
        *,
        fake_model: bool,
        is_revision: bool,
    ) -> Verdict:
        claim_results: list[ClaimVerdict] = []
        for claim in claims:
            related = [item for item in evidence_pool if item.claim_id == claim.id]
            valid_related = [item for item in related if item.status == "valid"]
            evidence_ids = [item.id for item in valid_related]
            confidence = calculate_claim_confidence(claim.id, valid_related, assessments)
            has_against = any(item.stance == "against" for item in valid_related)
            fact_ids = {fact_id for item in valid_related for fact_id in item.fact_ids}
            is_absolute = any(
                token in claim.text for token in ("一定", "必然", "所有", "绝不", "自动转走")
            )
            has_old_news_conflict = any(
                conflict.claim_id == claim.id and conflict.conflict_type == "old_news_repost"
                for conflict in timeline_conflicts
            )
            is_damaged_battery_denial = "损坏" in claim.text and "没有问题" in claim.text
            is_charge_management_claim = (
                ("100%" in claim.text or "充满" in claim.text)
                and any(token in claim.text for token in ("停止", "管理"))
            )
            missing = [] if valid_related else ["缺少可追溯证据"]
            if not valid_related:
                label = "缺乏证据"
                rationale = "没有足够的可追溯证据支持或反驳该主张。"
            elif has_old_news_conflict:
                label = "基本不实"
                rationale = "可追溯日期证据显示该事故为旧闻，转发日期不能证明其今天发生。"
            elif is_damaged_battery_denial and {"F03", "F04"} & fact_ids:
                label = "虚假信息"
                rationale = "安全资料要求损坏或鼓包电池停止使用，不能将其视为没有风险。"
            elif is_charge_management_claim and {"F01", "F02"} & fact_ids:
                label = "基本真实"
                rationale = "厂商资料显示正常设备在充满后通常会停止或管理充电，但仍需遵守安全使用条件。"
            elif is_absolute and (has_against or {"F01", "F02", "F_QR_01", "F_QR_02"} & fact_ids):
                label = "误导性表述"
                rationale = "证据显示风险或危害取决于后续操作与使用条件，不能支持绝对化的必然结论。"
            elif has_against:
                label = "基本不实"
                rationale = "现有较可信证据与该主张相反。"
            else:
                label = "部分真实"
                rationale = "证据提供了有限支持，但仍受适用条件限制。"
            if any(
                conflict.claim_id == claim.id and conflict.severity == "high"
                for conflict in timeline_conflicts
            ):
                confidence = max(0.2, round(confidence - 0.1, 2))
                rationale = f"{rationale} 时间线审查发现高风险冲突。"
            if any(
                issue.claim_id in (None, claim.id) and issue.severity == "high"
                for issue in red_team_issues
            ):
                confidence = max(0.2, round(confidence - 0.15, 2))
            claim_results.append(
                ClaimVerdict(
                    claim_id=claim.id,
                    label=label,
                    confidence=confidence,
                    rationale=rationale,
                    evidence_ids=evidence_ids,
                    missing_evidence=missing,
                )
            )
        labels = [item.label for item in claim_results]
        overall = (
            "缺乏证据"
            if "缺乏证据" in labels
            else "误导性表述"
            if "误导性表述" in labels
            else labels[0]
        )
        confidence = round(
            sum(item.confidence for item in claim_results) / max(1, len(claim_results)), 2
        )
        fixture = {
            "label": overall,
            "confidence": confidence,
            "reasoning_summary": "结论仅基于已引用证据、来源评分和条件限制。",
            "claim_results": [item.model_dump() for item in claim_results],
            "unresolved_claim_ids": [
                item.claim_id for item in claim_results if item.missing_evidence
            ],
            "revision_summary": "已根据红队反馈降低过度自信并保留条件。" if is_revision else None,
        }
        result = self._call(
            Verdict,
            {
                "claims": [claim.model_dump() for claim in claims],
                "evidence": [item.model_dump() for item in evidence_pool],
                "timeline_conflicts": [item.model_dump() for item in timeline_conflicts],
                "agent_reviews": [item.model_dump() for item in agent_reviews],
                "red_team_issues": [item.model_dump() for item in red_team_issues],
                "fixture": fixture if fake_model else None,
            },
            input_refs=[item.id for item in evidence_pool]
            + [issue.id for issue in red_team_issues]
            + [conflict.id for conflict in timeline_conflicts]
            + [review.agent_id for review in agent_reviews],
        )
        if fake_model:
            return result
        calibrated_results = []
        valid_evidence_ids = {item.id for item in evidence_pool if item.status == "valid"}
        for item in result.claim_results:
            calibrated_results.append(
                item.model_copy(
                    update={
                        "confidence": calculate_claim_confidence(
                            item.claim_id,
                            [
                                evidence
                                for evidence in evidence_pool
                                if evidence.id in valid_evidence_ids
                            ],
                            assessments,
                        ),
                        "evidence_ids": [
                            evidence_id for evidence_id in item.evidence_ids if evidence_id in valid_evidence_ids
                        ],
                    }
                )
            )
        unresolved = [item.claim_id for item in calibrated_results if item.missing_evidence]
        return result.model_copy(
            update={
                "claim_results": calibrated_results,
                "confidence": round(
                    sum(item.confidence for item in calibrated_results) / max(1, len(calibrated_results)),
                    2,
                ),
                "unresolved_claim_ids": unresolved,
            }
        )
