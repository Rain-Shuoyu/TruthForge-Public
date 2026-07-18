from truthforge.models.domain import (
    ClaimVerdict,
    Evidence,
    EvidenceExcerpt,
    KeyConclusion,
    RedTeamIssue,
    Source,
    Verdict,
)
from truthforge.services.report_formatter import ReportFormatter


def test_report_uses_unresolved_red_team_resolution_reason_as_limitation():
    verdict = Verdict(
        label="误导性表述",
        confidence=0.7,
        reasoning_summary="需要保留证据限制。",
        claim_results=[
            ClaimVerdict(
                claim_id="C1",
                label="误导性表述",
                confidence=0.7,
                rationale="需要保留证据限制。",
            )
        ],
    )
    issue = RedTeamIssue(
        id="RT1",
        category="missing_evidence",
        description="补充独立调查来源。",
        severity="high",
        claim_id="C1",
        recommended_route="evidence",
        resolution="unresolved",
        resolution_reason="已执行一次强制补证，但未产生被最终裁决引用的可用新证据。",
    )

    markdown = ReportFormatter().format(verdict, [], [], {}, [], [], red_team_issues=[issue])

    assert issue.resolution_reason in markdown
    assert issue.description not in markdown


def test_report_summary_uses_article_body_without_navigation_noise():
    verdict = Verdict(
        label="基本不实",
        confidence=0.7,
        reasoning_summary="检测没有发现棉花成分。",
        claim_results=[
            ClaimVerdict(
                claim_id="C1",
                label="基本不实",
                confidence=0.7,
                rationale="检测没有发现棉花成分。",
                evidence_ids=["E1"],
            )
        ],
    )
    source = Source(
        id="S1",
        title="肉松检测通报",
        locator="https://example.test/report",
        publisher="监管机构",
        snapshot_status="stored",
    )
    evidence = Evidence(
        id="E1",
        claim_id="C1",
        source_id="S1",
        quote=(
            "[首页](https://example.test/) ![](https://example.test/logo.png) "
            "# 肉松检测通报 检测结果显示肉松为动物肌肉组织，未检出棉花纤维。"
        ),
        stance="against",
        extraction_method="text_extract",
    )

    markdown = ReportFormatter().format(
        verdict,
        [
            KeyConclusion(
                conclusion_id="K1",
                claim_id="C1",
                text="检测没有发现棉花成分。",
                evidence_ids=["E1"],
                evidence_excerpts=[
                    EvidenceExcerpt(
                        evidence_id="E1",
                        text="检测结果显示肉松为动物肌肉组织，未检出棉花纤维。",
                    )
                ],
                support_status="supported",
            )
        ],
        [evidence],
        {source.id: source},
        [],
        [],
    )

    assert "检测结果显示肉松为动物肌肉组织" in markdown
    assert "首页" not in markdown
    assert "![]" not in markdown


def test_report_uses_safe_fallback_when_no_llm_excerpt_is_available():
    verdict = Verdict(label="基本不实", confidence=0.7, reasoning_summary="测试结论。")
    source = Source(
        id="S1",
        title="网页来源",
        locator="https://example.test/report",
        publisher="监管机构",
        snapshot_status="stored",
    )
    evidence = Evidence(
        id="E1",
        claim_id="C1",
        source_id="S1",
        quote="[首页](https://example.test/) ![](https://example.test/logo.png) 正文事实。",
        stance="against",
        extraction_method="text_extract",
    )

    markdown = ReportFormatter().format(
        verdict,
        [
            KeyConclusion(
                conclusion_id="K1",
                claim_id="C1",
                text="测试结论。",
                evidence_ids=["E1"],
                support_status="supported",
            )
        ],
        [evidence],
        {source.id: source},
        [],
        [],
    )

    assert "已验证的来源，详见引用。" in markdown
    assert "首页" not in markdown
    assert "![]" not in markdown
