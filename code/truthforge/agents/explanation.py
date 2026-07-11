"""Evidence-bound final report agent."""

from __future__ import annotations

from truthforge.agents.base import BaseAgent
from truthforge.models.domain import (
    AgentReview,
    Evidence,
    ExplanationOutput,
    Source,
    TimelineConflict,
    Verdict,
)


class ExplanationAgent(BaseAgent):
    agent_id = "explanation"

    def write(
        self,
        verdict: Verdict,
        evidence_pool: list[Evidence],
        sources: dict[str, Source],
        conflicts: list[TimelineConflict],
        agent_reviews: list[AgentReview],
        *,
        fake_model: bool,
    ) -> ExplanationOutput:
        cited = []
        for evidence in evidence_pool:
            source = sources[evidence.source_id]
            cited.append(
                f"- [{evidence.id}] {source.title}（{source.locator}）：{evidence.quote[:240]}"
            )
        claim_lines = [
            f"- {item.claim_id}：{item.label}（置信度 {item.confidence:.2f}）——{item.rationale}"
            for item in verdict.claim_results
        ]
        conflict_text = (
            "\n".join(f"- {item.description}" for item in conflicts)
            or "- 未发现可确认的时间线冲突。"
        )
        review_text = (
            "\n".join(f"- {item.agent_id}：{item.summary}" for item in agent_reviews)
            or "- 无额外审查说明。"
        )
        full_report = "\n".join(
            [
                "# TruthForge 考证报告",
                "## 结论",
                f"{verdict.label}（置信度 {verdict.confidence:.2f}）",
                "## 主张结论",
                *claim_lines,
                "## 核心依据",
                *(cited or ["- 未获得可追溯证据。"]),
                "## 时间线检查",
                conflict_text,
                "## 多 Agent 审查摘要",
                review_text,
                "## 未解决问题",
                *(verdict.unresolved_claim_ids or ["- 无。"]),
                "## 建议",
                "避免把条件性风险表述成必然结果；若设备过热、破损或配件不合规，应停止使用并寻求专业处理。",
            ]
        )
        short_report = (
            f"【结论】{verdict.label}。现有证据显示应区分正常使用与异常条件，"
            "不能把风险直接表述为必然发生。"
        )
        fixture = {"full_report": full_report, "short_report": short_report}
        return self._call(
            ExplanationOutput,
            {
                "verdict": verdict.model_dump(),
                "evidence": [
                    {
                        "id": item.id,
                        "claim_id": item.claim_id,
                        "source_id": item.source_id,
                        "quote": item.quote[:320],
                        "stance": item.stance,
                        "directness": item.directness,
                        "relevance": item.relevance,
                    }
                    for item in evidence_pool
                ],
                "agent_reviews": [item.model_dump() for item in agent_reviews],
                "fixture": fixture if fake_model else None,
            },
            input_refs=[item.id for item in evidence_pool]
            + [item.agent_id for item in agent_reviews],
        )
