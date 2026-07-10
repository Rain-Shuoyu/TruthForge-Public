from truthforge.models.domain import Evidence
from truthforge.tools.timeline import TimelineTool


def test_timeline_reports_large_date_gap_as_old_news_risk():
    tool = TimelineTool()
    evidence = [
        Evidence(
            id="E1",
            claim_id="C1",
            source_id="S1",
            quote="报道发布于 2023-01-01",
            stance="neutral",
            extraction_method="test",
        ),
        Evidence(
            id="E2",
            claim_id="C1",
            source_id="S2",
            quote="转发日期为 2025-02-01",
            stance="neutral",
            extraction_method="test",
        ),
    ]
    conflicts = tool.detect_conflicts(tool.extract_events(evidence))
    assert conflicts[0].conflict_type == "old_news_repost"


def test_unknown_dates_do_not_create_conflicts():
    tool = TimelineTool()
    evidence = [
        Evidence(
            id="E1",
            claim_id="C1",
            source_id="S1",
            quote="没有明确日期",
            stance="neutral",
            extraction_method="test",
        )
    ]
    assert tool.detect_conflicts(tool.extract_events(evidence)) == []
