"""Transparent, deterministic source credibility scoring."""

from __future__ import annotations

from pathlib import Path

import yaml

from truthforge.models.domain import CredibilityAssessment, Source


class CredibilityTool:
    rule_version = "1.0"

    def __init__(self, rules_path: Path) -> None:
        self.rules = yaml.safe_load(rules_path.read_text(encoding="utf-8"))

    def assess(self, evidence_id: str, source: Source) -> CredibilityAssessment:
        base = float(self.rules.get(source.source_type, self.rules["unknown"]))
        score = base
        factors = {"source_type": base}
        bonuses = self.rules["bonuses"]
        penalties = self.rules["penalties"]
        if source.is_original:
            value = float(bonuses["original_source"])
            score += value
            factors["original_source"] = value
        if source.has_original_link:
            value = float(bonuses["original_link"])
            score += value
            factors["original_link"] = value
        if source.is_anonymous:
            value = float(penalties["anonymous"])
            score -= value
            factors["anonymous"] = -value
        if source.has_marketing_language:
            value = float(penalties["marketing_language"])
            score -= value
            factors["marketing_language"] = -value
        if not source.published_at:
            value = float(penalties["missing_date"])
            score -= value
            factors["missing_date"] = -value
        score = round(max(0.0, min(1.0, score)), 2)
        level = "high" if score >= 0.75 else "medium" if score >= 0.45 else "low"
        return CredibilityAssessment(
            evidence_id=evidence_id,
            source_id=source.id,
            score=score,
            level=level,
            rule_version=self.rule_version,
            factors=factors,
            reason=self._reason(source, score),
        )

    @staticmethod
    def _reason(source: Source, score: float) -> str:
        details = [f"来源类型为{source.source_type}"]
        if source.is_original:
            details.append("可视为原始来源")
        if source.has_original_link:
            details.append("链接可追溯")
        if source.is_anonymous:
            details.append("匿名信息显著降权")
        if not source.published_at:
            details.append("发布日期缺失")
        return f"{'；'.join(details)}，规则评分为 {score:.2f}。"
