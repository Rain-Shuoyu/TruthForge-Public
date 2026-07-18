"""Deterministic Markdown rendering with verified source citations."""

from __future__ import annotations

from truthforge.models.domain import (
    AgentReview,
    Evidence,
    KeyConclusion,
    RedTeamIssue,
    Source,
    TimelineConflict,
    Verdict,
)


class ReportFormatter:
    def format(
        self,
        verdict: Verdict,
        conclusions: list[KeyConclusion],
        evidence_pool: list[Evidence],
        sources: dict[str, Source],
        conflicts: list[TimelineConflict],
        reviews: list[AgentReview],
        retrieval_outcomes: dict[str, dict[str, object]] | None = None,
        red_team_issues: list[RedTeamIssue] | None = None,
    ) -> str:
        evidence_by_id = {item.id: item for item in evidence_pool}
        source_numbers: dict[str, int] = {}

        def citation_suffix(evidence_ids: list[str]) -> str:
            citations: list[str] = []
            for evidence_id in evidence_ids:
                evidence = evidence_by_id.get(evidence_id)
                if evidence is None or evidence.source_id not in sources:
                    continue
                if evidence.source_id not in source_numbers:
                    source_numbers[evidence.source_id] = len(source_numbers) + 1
                citations.append(f"[{source_numbers[evidence.source_id]}]")
            return "".join(dict.fromkeys(citations))

        lines = [
            "# TruthForge 考证报告",
            "## 结论",
            f"{verdict.label}（置信度 {verdict.confidence:.2f}）",
            "## 核心结论",
        ]
        if conclusions:
            for conclusion in conclusions:
                lines.append(f"- {conclusion.text}{citation_suffix(conclusion.evidence_ids)}")
        else:
            lines.append("- 当前没有可生成的结构化结论。")

        cited_evidence_ids = {
            evidence_id for conclusion in conclusions for evidence_id in conclusion.evidence_ids
        }
        cited_evidence = [
            evidence_by_id[evidence_id]
            for evidence_id in cited_evidence_ids
            if evidence_id in evidence_by_id and evidence_by_id[evidence_id].source_id in sources
        ]
        lines.append("## 证据摘要")
        if cited_evidence:
            excerpts_by_evidence_id = {
                excerpt.evidence_id: excerpt.text
                for conclusion in conclusions
                for excerpt in conclusion.evidence_excerpts
            }
            for evidence in cited_evidence:
                source = sources[evidence.source_id]
                suffix = citation_suffix([evidence.id])
                excerpt = excerpts_by_evidence_id.get(evidence.id, "已验证的来源，详见引用。")
                lines.append(f"- {source.title}：{excerpt}{suffix}")
        else:
            lines.append(self._no_evidence_message(retrieval_outcomes))

        lines.append("## 可信度与时间线")
        credibility = next((item.summary for item in reviews if item.agent_id == "credibility"), None)
        if credibility:
            lines.append(f"- 来源可信度：{credibility}")
        if conflicts:
            lines.extend(f"- 时间线：{item.description}" for item in conflicts[:3])
        elif not credibility:
            lines.append("- 未发现可确认的时间线冲突；缺失日期不作推断。")

        limitations = self._limitations(verdict, red_team_issues or [])
        lines.append("## 主要限制与红队复核")
        if limitations:
            lines.extend(f"- {item}" for item in limitations)
        else:
            lines.append("- 红队复核未发现会改变当前标签的关键遗漏。")

        lines.extend(
            [
                "## 最终建议",
                f"- {self._recommendation(verdict)}",
                "## 短版辟谣文案",
                f"- {self._short_copy(verdict)}",
                "## 来源",
            ]
        )
        if source_numbers:
            for source_id, number in source_numbers.items():
                source = sources[source_id]
                snapshot = "；已使用本地快照" if source.snapshot_status == "stored" else ""
                lines.append(
                    f"[{number}] {source.publisher or '未知机构'}，{source.title}，{source.locator}{snapshot}。"
                )
        else:
            lines.append("- 无可引用来源。")
        return "\n".join(lines)

    @staticmethod
    def _limitations(verdict: Verdict, issues: list[RedTeamIssue]) -> list[str]:
        items = [
            missing
            for result in verdict.claim_results
            for missing in result.missing_evidence
            if missing.strip()
        ]
        items.extend(
            issue.resolution_reason
            if issue.resolution in {"unresolved", "blocked"} and issue.resolution_reason
            else issue.description
            for issue in issues
            if issue.resolution != "addressed" and issue.description.strip()
        )
        return list(dict.fromkeys(items))[:3]

    @staticmethod
    def _recommendation(verdict: Verdict) -> str:
        if verdict.label == "缺乏证据":
            return "不要依据当前传闻采取高风险行动；等待可追溯来源或权威说明。"
        if verdict.label in {"误导性表述", "部分真实"}:
            return "区分正常情形与异常风险，避免把条件性风险表述为必然结果。"
        if verdict.label in {"基本不实", "虚假信息"}:
            return "不要转发该说法；优先参考原始机构或权威安全资料。"
        return "仍应遵守来源中明确的适用条件和安全建议。"

    @staticmethod
    def _short_copy(verdict: Verdict) -> str:
        summary = verdict.reasoning_summary.replace("\n", " ").strip()
        return f"【{verdict.label}】{summary[:180]}"

    @staticmethod
    def _no_evidence_message(retrieval_outcomes: dict[str, dict[str, object]] | None) -> str:
        outcomes = retrieval_outcomes or {}
        codes = {
            attempt.get("error_code")
            for outcome in outcomes.values()
            if isinstance(outcome, dict)
            for attempt in [outcome.get("last_attempt")]
            if isinstance(attempt, dict)
        }
        if "no_topical_match" in codes:
            return "- 未检索到覆盖核心主张主题的可验证证据。"
        if "no_semantic_match" in codes:
            return "- 候选来源未覆盖主张的核心关系或必要条件。"
        return "- 当前没有可引用的有效证据。"
