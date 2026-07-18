"""LLM semantic admission boundary for retrieved evidence."""

from __future__ import annotations

from truthforge.agents.base import BaseAgent
from truthforge.models.domain import Claim, EvidenceAdmission, RequirementSupport, ToolItem


class EvidenceAdmissionAgent(BaseAgent):
    agent_id = "evidence_admission"

    def assess(
        self,
        claim: Claim,
        item: ToolItem,
        *,
        stage: str,
        fake_model: bool,
        candidate_admission: EvidenceAdmission | None = None,
    ) -> EvidenceAdmission:
        fixture = self._fixture(claim, item, stage) if fake_model else None
        return self._call(
            EvidenceAdmission,
            {
                "claim": claim.model_dump(),
                "candidate": {
                    "source_id": item.source.id,
                    "title": item.source.title,
                    "publisher": item.source.publisher,
                    "locator": item.source.locator,
                    "text": item.quote,
                    "content_hash": item.content_hash,
                    "deterministic_prefilter_reason": item.retrieval_reason,
                },
                "stage": stage,
                "candidate_admission": (
                    candidate_admission.model_dump()
                    if stage == "web_body" and candidate_admission is not None
                    else None
                ),
                "fixture": fixture,
            },
            input_refs=[claim.id, item.source.id],
        )

    @staticmethod
    def _covered_requirement_ids(
        claim: Claim, item: ToolItem, *, decision: str
    ) -> list[str]:
        if decision != "direct_evidence":
            return []
        text = f"{item.source.title}\n{item.quote}".lower()
        source_type = item.source.source_type.lower()
        official_source = source_type in {"government", "manufacturer_official"}
        manufacturer_source = source_type == "manufacturer_official"
        covered: list[str] = []
        for requirement in claim.requirements:
            requirement_text = requirement.text.lower()
            matches = requirement_text in text
            if "厂商充电管理" in requirement_text:
                matches = manufacturer_source and any(
                    phrase in text
                    for phrase in (
                        "charging",
                        "charger",
                        "charge control",
                        "充电",
                        "充满",
                    )
                )
            elif "过热" in requirement_text and "风险" in requirement_text:
                matches = any(
                    phrase in text
                    for phrase in (
                        "overheat",
                        "overheating",
                        "fire",
                        "damage",
                        "damaged",
                        "高温",
                        "过热",
                        "火灾",
                        "损坏",
                        "非认证",
                    )
                )
            elif "权威电池安全" in requirement_text:
                matches = official_source and any(
                    phrase in text for phrase in ("battery", "lithium", "电池", "锂")
                )
            elif "损坏或鼓包电池" in requirement_text:
                matches = any(
                    phrase in text
                    for phrase in (
                        "stop using",
                        "damaged battery",
                        "swollen",
                        "停止使用",
                        "损坏",
                        "鼓包",
                    )
                )
            elif "原始报道" in requirement_text:
                matches = item.source.is_original and (
                    item.source.canonical_source_id in {None, item.source.id}
                )
            elif "转发日期" in requirement_text:
                matches = item.source.canonical_source_id not in {None, item.source.id}
            elif "权威反诈或安全" in requirement_text:
                matches = official_source and any(
                    phrase in text for phrase in ("qr", "二维码", "scam", "诈骗")
                )
            elif "扫描后还需" in requirement_text:
                matches = any(
                    phrase in text
                    for phrase in (
                        "open the url",
                        "log in",
                        "password",
                        "malware",
                        "打开",
                        "登录",
                        "密码",
                        "授权",
                    )
                )
            elif "充满后的充电控制" in requirement_text:
                matches = any(
                    phrase in text
                    for phrase in (
                        "stops charging",
                        "not transmit energy",
                        "charge control",
                        "optimized battery charging",
                        "100%",
                        "充满",
                        "停止充电",
                        "管理充电",
                    )
                )
            if matches:
                covered.append(requirement.id)
        return covered

    def _requirement_supports(
        claim: Claim, item: ToolItem, *, decision: str
    ) -> list[RequirementSupport]:
        covered_ids = EvidenceAdmissionAgent._covered_requirement_ids(claim, item, decision=decision)
        return [
            RequirementSupport(
                requirement_id=requirement.id,
                anchor=item.quote[:600],
                rationale="离线 fixture 的确定性来源与正文匹配该原子 requirement。",
            )
            for requirement in claim.requirements
            if requirement.id in covered_ids
        ]

    @staticmethod
    def _fixture(claim: Claim, item: ToolItem, stage: str) -> dict[str, object]:
        text = f"{item.source.title}\n{item.quote}".lower()
        claim_text = claim.text.lower()
        wifi_claim = any(term in claim_text for term in ("wifi", "wi-fi", "无线网"))
        qr_claim = any(term in claim_text for term in ("二维码", "扫码", "qr"))
        plastic_rice_claim = "塑料" in claim_text and ("米" in claim_text or "rice" in claim_text)
        battery_claim = any(term in claim_text for term in ("电池", "充电", "手机"))
        wifi_text = any(term in text for term in ("wifi", "wi-fi", "无线网", "热点"))
        credential_text = any(
            term in text
            for term in ("密码", "账号", "银行卡", "银行账户", "credential", "account", "bank")
        )
        qr_text = any(term in text for term in ("二维码", "扫码", "qr code", "qr"))
        plastic_rice_text = ("塑料" in text or "plastic" in text) and (
            "米" in text or "rice" in text
        )
        battery_text = any(term in text for term in ("电池", "充电", "锂", "battery", "charging"))
        content_hash = item.content_hash
        source_id = item.source.id
        if source_id == "S_FTC_QR" and not qr_claim:
            decision = "irrelevant"
            covered = []
            missing = ["陌生 WiFi 或伪造热点", "银行卡密码或账户凭证", "攻击链路"]
            reason = "材料讨论二维码链接诈骗，不覆盖当前主张的陌生 WiFi 攻击链路。"
        elif wifi_claim and not wifi_text:
            decision = "irrelevant"
            covered = []
            missing = ["陌生 WiFi 或伪造热点"]
            reason = "材料未覆盖当前主张要求的陌生 WiFi 或热点接入场景。"
        elif wifi_claim and not credential_text:
            decision = "background_only"
            covered = ["WiFi 或热点风险"]
            missing = ["银行卡密码或账户凭证泄露"]
            reason = "材料仅说明一般 WiFi 风险，未直接覆盖银行卡密码或账户凭证泄露。"
        elif qr_claim and not qr_text:
            decision = "irrelevant"
            covered = []
            missing = ["二维码扫描或链接跳转"]
            reason = "材料未覆盖当前主张的二维码操作或相关攻击链路。"
        elif plastic_rice_claim and not plastic_rice_text:
            decision = "irrelevant"
            covered = []
            missing = ["大米或食品样本", "塑料成分或塑料制成关系"]
            reason = "材料未同时覆盖大米对象与塑料成分关系，不能支持该主张。"
        elif battery_claim and not battery_text:
            decision = "irrelevant"
            covered = []
            missing = ["电池或充电场景"]
            reason = "材料未覆盖当前主张的电池或充电场景。"
        else:
            decision = "direct_evidence"
            covered = ["当前主张的核心主题"]
            missing = []
            reason = "材料覆盖当前主张的核心对象、关系或必要条件，可作为直接证据审查。"
        return {
            "claim_id": claim.id,
            "source_id": source_id,
            "content_hash": content_hash,
            "stage": stage,
            "decision": decision,
            "stance": item.stance,
            "relevance": max(item.relevance, 0.7) if decision == "direct_evidence" else item.relevance,
            "directness": max(item.directness, 0.7)
            if decision == "direct_evidence"
            else item.directness,
            "covered_claim_elements": covered,
            "missing_claim_elements": missing,
            "requirement_supports": [
                support.model_dump()
                for support in EvidenceAdmissionAgent._requirement_supports(
                    claim, item, decision=decision
                )
            ],
            "covered_requirement_ids": [],
            "reason": reason,
        }
