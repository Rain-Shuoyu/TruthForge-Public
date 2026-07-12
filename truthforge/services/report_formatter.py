"""Deterministic Markdown rendering with program-generated source citations."""

from __future__ import annotations

from truthforge.models.domain import (
    AgentReview,
    Evidence,
    KeyConclusion,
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
    ) -> str:
        evidence_by_id = {item.id: item for item in evidence_pool}
        source_numbers: dict[str, int] = {}
        lines = [
            "# TruthForge 考证报告",
            "## 结论",
            f"{verdict.label}（置信度 {verdict.confidence:.2f}）",
        ]
        lines.append("## 核心结论")
        for conclusion in conclusions:
            citations: list[str] = []
            for evidence_id in conclusion.evidence_ids:
                evidence = evidence_by_id.get(evidence_id)
                if evidence is None or evidence.source_id not in sources:
                    continue
                source_id = evidence.source_id
                if source_id not in source_numbers:
                    source_numbers[source_id] = len(source_numbers) + 1
                citations.append(f"[{source_numbers[source_id]}]")
            suffix = "" if not citations else "".join(dict.fromkeys(citations))
            lines.append(f"- {conclusion.text}{suffix}")
        if not conclusions:
            lines.append("- 当前没有可生成的结构化结论。")
        lines.extend(["## 时间线检查"])
        lines.extend(
            f"- {conflict.description}" for conflict in conflicts
        ) if conflicts else lines.append("- 未发现可确认的时间线冲突。")
        lines.extend(["## 多 Agent 审查摘要"])
        lines.extend(
            f"- {review.agent_id}：{review.summary}" for review in reviews
        ) if reviews else lines.append("- 无额外审查说明。")
        lines.extend(["## 未解决问题"])
        lines.extend(
            f"- {claim_id}" for claim_id in verdict.unresolved_claim_ids
        ) if verdict.unresolved_claim_ids else lines.append("- 无。")
        lines.extend(["## 来源"])
        if source_numbers:
            for source_id, number in source_numbers.items():
                source = sources[source_id]
                suffix = "；已使用本地快照" if source.snapshot_status == "stored" else ""
                lines.append(
                    f"[{number}] {source.publisher or '未知机构'}，{source.title}，{source.locator}{suffix}。"
                )
        else:
            lines.append("- 无可引用来源。")
        return "\n".join(lines)
