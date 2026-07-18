"""Verdict agent with citation-bounded reconciliation."""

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
    Source,
    TimelineConflict,
    Verdict,
)
from truthforge.services.citation_guard import CitationGuard
from truthforge.services.confidence import calculate_claim_confidence


def _overall_label(results: list[ClaimVerdict]) -> str:
    labels = {item.label for item in results}
    if "缺乏证据" in labels:
        return "缺乏证据"
    if len(labels) == 1:
        return results[0].label
    if "误导性表述" in labels:
        return "误导性表述"
    return "部分真实"


def _confidence(
    claim_id: str,
    label: str,
    evidence: list[Evidence],
    assessments: list[CredibilityAssessment],
    conflicts: list[TimelineConflict],
    red_team_issues: list[RedTeamIssue],
) -> float:
    neutral_fallback_stance = {
        "真实": "support",
        "基本真实": "support",
        "误导性表述": "against",
        "基本不实": "against",
        "虚假信息": "against",
    }.get(label)
    confidence = calculate_claim_confidence(
        claim_id,
        evidence,
        assessments,
        neutral_fallback_stance=neutral_fallback_stance,
    )
    if any(item.claim_id == claim_id and item.severity == "high" for item in conflicts):
        confidence = max(0.2, round(confidence - 0.1, 2))
    if any(
        item.claim_id in {None, claim_id}
        and item.severity == "high"
        and item.resolution == "pending"
        for item in red_team_issues
    ):
        confidence = max(0.2, round(confidence - 0.1, 2))
    return confidence


def _insufficient_result(claim_id: str, evidence_ids: list[str], reason: str) -> ClaimVerdict:
    return ClaimVerdict(
        claim_id=claim_id,
        label="缺乏证据",
        confidence=0.45 if evidence_ids else 0.2,
        rationale=reason,
        evidence_ids=evidence_ids,
        missing_evidence=["需要更多直接、可追溯的证据"] if not evidence_ids else [],
    )


class VerdictAgent(BaseAgent):
    agent_id = "verdict"

    @staticmethod
    def _fixture_results(claims: list[Claim], evidence: list[Evidence], conflicts: list[TimelineConflict]):
        results: list[ClaimVerdict] = []
        for claim in claims:
            related = [item for item in evidence if item.claim_id == claim.id]
            evidence_ids = [item.id for item in related]
            fact_ids = {fact_id for item in related for fact_id in item.fact_ids}
            has_against = any(item.stance == "against" for item in related)
            absolute = any(token in claim.text for token in ("一定", "必然", "所有", "绝不", "自动转走"))
            old_news = any(
                item.claim_id == claim.id and item.conflict_type == "old_news_repost"
                for item in conflicts
            )
            damaged_battery_denial = "损坏" in claim.text and "没有问题" in claim.text
            charge_management = (
                ("100%" in claim.text or "充满" in claim.text)
                and any(token in claim.text for token in ("停止", "管理"))
            )
            if not related:
                results.append(
                    _insufficient_result(
                        claim.id, [], "没有足够的可追溯证据支持或反驳该主张。"
                    )
                )
            elif old_news:
                results.append(
                    ClaimVerdict(
                        claim_id=claim.id,
                        label="基本不实",
                        confidence=0.75,
                        rationale="可追溯日期显示这是旧闻，转发日期不能证明它今天发生。",
                        evidence_ids=evidence_ids,
                    )
                )
            elif damaged_battery_denial and {"F03", "F04"} & fact_ids:
                results.append(
                    ClaimVerdict(
                        claim_id=claim.id,
                        label="虚假信息",
                        confidence=0.8,
                        rationale="安全资料要求停止使用损坏或鼓包电池，不能将其视为没有风险。",
                        evidence_ids=evidence_ids,
                    )
                )
            elif charge_management and {"F01", "F02"} & fact_ids:
                results.append(
                    ClaimVerdict(
                        claim_id=claim.id,
                        label="基本真实",
                        confidence=0.8,
                        rationale="厂商资料显示正常设备会在充满后停止或管理充电，但仍应遵守安全使用条件。",
                        evidence_ids=evidence_ids,
                    )
                )
            elif absolute and (has_against or {"F01", "F02", "F_QR_01", "F_QR_02"} & fact_ids):
                results.append(
                    ClaimVerdict(
                        claim_id=claim.id,
                        label="误导性表述",
                        confidence=0.75,
                        rationale="现有证据表明风险取决于设备状态、后续操作和使用条件，不能支持绝对化说法。",
                        evidence_ids=evidence_ids,
                    )
                )
            elif has_against:
                results.append(
                    ClaimVerdict(
                        claim_id=claim.id,
                        label="基本不实",
                        confidence=0.7,
                        rationale="现有可追溯证据与该主张相反。",
                        evidence_ids=evidence_ids,
                    )
                )
            else:
                results.append(
                    ClaimVerdict(
                        claim_id=claim.id,
                        label="部分真实",
                        confidence=0.6,
                        rationale="现有证据提供了有限支持，结论仍受适用条件限制。",
                        evidence_ids=evidence_ids,
                    )
                )
        return results

    def decide(
        self,
        claims: list[Claim],
        evidence_pool: list[Evidence],
        assessments: list[CredibilityAssessment],
        contradictions: list[Contradiction],
        timeline_conflicts: list[TimelineConflict],
        agent_reviews: list[AgentReview],
        red_team_issues: list[RedTeamIssue],
        sources: dict[str, Source] | None = None,
        forced_evidence_outcomes: dict[str, str] | None = None,
        *,
        citation_guard: CitationGuard,
        fake_model: bool,
        is_revision: bool,
    ) -> Verdict:
        del contradictions, forced_evidence_outcomes
        allowed = citation_guard.allowed_evidence_by_claim(evidence_pool, sources or {})
        citeable = [
            item
            for item in evidence_pool
            if item.id in allowed.get(item.claim_id, [])
        ]
        fixture_results = self._fixture_results(claims, citeable, timeline_conflicts)
        fixture = {
            "label": _overall_label(fixture_results),
            "confidence": round(
                sum(item.confidence for item in fixture_results) / max(1, len(fixture_results)), 2
            ),
            "reasoning_summary": "结论仅基于已验证来源、可信度评分、时间线和适用条件。",
            "claim_results": [item.model_dump() for item in fixture_results],
            "unresolved_claim_ids": [
                item.claim_id for item in fixture_results if item.label == "缺乏证据"
            ],
            "revision_summary": "已根据红队反馈收紧表述并保留条件。" if is_revision else None,
        }
        result = self._call(
            Verdict,
            {
                "claims": [claim.model_dump() for claim in claims],
                "evidence": [item.model_dump() for item in citeable],
                "credibility_assessments": [item.model_dump() for item in assessments],
                "timeline_conflicts": [item.model_dump() for item in timeline_conflicts],
                "agent_reviews": [item.model_dump() for item in agent_reviews],
                "red_team_issues": [item.model_dump() for item in red_team_issues[:3]],
                "fixture": fixture if fake_model else None,
            },
            input_refs=[item.id for item in citeable]
            + [item.id for item in timeline_conflicts]
            + [item.id for item in red_team_issues[:3]],
        )
        by_claim: dict[str, ClaimVerdict] = {}
        duplicates: set[str] = set()
        claim_ids = {claim.id for claim in claims}
        for item in result.claim_results:
            if item.claim_id not in claim_ids:
                continue
            if item.claim_id in by_claim:
                duplicates.add(item.claim_id)
                continue
            by_claim[item.claim_id] = item
        reconciled: list[ClaimVerdict] = []
        for claim in claims:
            allowed_ids = set(allowed.get(claim.id, []))
            available_ids = [item.id for item in citeable if item.claim_id == claim.id]
            model_result = by_claim.get(claim.id)
            if model_result is None or claim.id in duplicates:
                reconciled.append(
                    _insufficient_result(
                        claim.id,
                        available_ids,
                        "裁决模型未能为该主张生成唯一、可核验的结论。",
                    )
                )
                continue
            evidence_ids = [item for item in model_result.evidence_ids if item in allowed_ids]
            if model_result.label != "缺乏证据" and not evidence_ids:
                reconciled.append(
                    _insufficient_result(
                        claim.id,
                        available_ids,
                        "当前没有足够的有效引用支撑确定性判断。",
                    )
                )
                continue
            missing_evidence = list(dict.fromkeys(model_result.missing_evidence))[:3]
            confidence = _confidence(
                claim.id,
                model_result.label,
                [item for item in citeable if item.id in evidence_ids],
                assessments,
                timeline_conflicts,
                red_team_issues,
            )
            if missing_evidence:
                confidence = min(confidence, 0.7)
            if model_result.label == "缺乏证据":
                reconciled.append(
                    model_result.model_copy(
                        update={
                            "confidence": min(confidence, 0.45),
                            "evidence_ids": evidence_ids,
                            "missing_evidence": missing_evidence,
                        }
                    )
                )
                continue
            reconciled.append(
                model_result.model_copy(
                    update={
                        "confidence": confidence,
                        "evidence_ids": evidence_ids,
                        "missing_evidence": missing_evidence,
                    }
                )
            )
        unresolved = [item.claim_id for item in reconciled if item.label == "缺乏证据"]
        overall_confidence = round(
            sum(item.confidence for item in reconciled) / max(1, len(reconciled)), 2
        )
        if any(item.missing_evidence for item in reconciled):
            overall_confidence = min(overall_confidence, 0.7)
        return result.model_copy(
            update={
                "label": _overall_label(reconciled),
                "confidence": overall_confidence,
                "reasoning_summary": "；".join(
                    f"{item.claim_id}：{item.rationale}" for item in reconciled
                ),
                "claim_results": reconciled,
                "unresolved_claim_ids": unresolved,
                "revision_summary": "已完成一次有界反思并保留条件限制。"
                if is_revision
                else result.revision_summary,
            }
        )
