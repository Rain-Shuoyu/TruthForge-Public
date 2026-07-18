from truthforge.models.domain import Evidence, Source, TemporalObservation
from truthforge.tools.timeline import TimelineTool


def test_timeline_reports_manifest_event_and_repost_as_old_news_risk():
    tool = TimelineTool()
    original = Source(
        id="S_ORIGINAL",
        title="Original",
        locator="fixture://original",
        temporal_observations=[
            TemporalObservation(
                id="event_date",
                role="event",
                raw_value="2023-01-01",
                normalized_start="2023-01-01",
                normalized_end="2023-01-01",
                precision="day",
                basis="manifest_declared",
                source_id="S_ORIGINAL",
            )
        ],
    )
    repost = Source(
        id="S_REPOST",
        title="Repost",
        locator="fixture://repost",
        temporal_observations=[
            TemporalObservation(
                id="repost_date",
                role="repost",
                raw_value="2025-02-01",
                normalized_start="2025-02-01",
                normalized_end="2025-02-01",
                precision="day",
                basis="manifest_declared",
                source_id="S_REPOST",
            )
        ],
    )
    evidence = [
        Evidence(
            id="E1",
            claim_id="C1",
            source_id="S_ORIGINAL",
            quote="Original event",
            stance="neutral",
            extraction_method="test",
            temporal_observation_ids=["event_date"],
        ),
        Evidence(
            id="E2",
            claim_id="C1",
            source_id="S_REPOST",
            quote="Later repost",
            stance="neutral",
            extraction_method="test",
            temporal_observation_ids=["repost_date"],
        ),
    ]

    conflicts = tool.detect_conflicts(
        tool.extract_events(evidence, sources={original.id: original, repost.id: repost}),
        claim_texts={"C1": "这条新闻今天刚发生"},
    )

    assert conflicts[0].conflict_type == "old_news_repost"
    assert conflicts[0].certainty == "confirmed"
    assert conflicts[0].related_observation_ids == ["event_date", "repost_date"]


def test_partial_dates_preserve_uncertainty_without_old_news_verdict():
    tool = TimelineTool()
    evidence = [
        Evidence(
            id="E1",
            claim_id="C1",
            source_id="S1",
            quote="发生于 2023-12",
            stance="neutral",
            extraction_method="test",
        ),
        Evidence(
            id="E2",
            claim_id="C1",
            source_id="S2",
            quote="转发日期为 2025-12",
            stance="neutral",
            extraction_method="test",
        ),
    ]

    conflicts = tool.detect_conflicts(
        tool.extract_events(evidence), claim_texts={"C1": "这件事今天刚发生"}
    )

    assert conflicts[0].conflict_type == "date_uncertain"
    assert conflicts[0].certainty == "unresolved"


def test_legacy_complete_date_repost_still_reports_old_news_risk():
    tool = TimelineTool()
    evidence = [
        Evidence(
            id="E1",
            claim_id="C1",
            source_id="S1",
            quote="发生于 2023-01-01",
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


def test_unlabelled_years_in_body_do_not_become_publication_dates():
    event = Evidence(
        id="E1",
        claim_id="C1",
        source_id="S1",
        quote="研究参考文献发表于 2023-01-01，图片路径包含 /2025/02/01/。",
        stance="neutral",
        extraction_method="test",
    )

    timeline_event = TimelineTool().extract_events([event])[0]

    assert timeline_event.date is None
    assert timeline_event.precision == "unknown"


def test_observations_must_be_selected_resolved_and_bound_to_current_evidence():
    source = Source(
        id="S1",
        title="Source",
        locator="fixture://source",
        temporal_observations=[
            TemporalObservation(
                id="selected",
                role="publication",
                raw_value="2025-02-01",
                normalized_start="2025-02-01",
                normalized_end="2025-02-01",
                precision="day",
                basis="manifest_declared",
                source_id="S1",
                evidence_id="E1",
            ),
            TemporalObservation(
                id="foreign",
                role="event",
                raw_value="2023-01-01",
                normalized_start="2023-01-01",
                normalized_end="2023-01-01",
                precision="day",
                basis="manifest_declared",
                source_id="S1",
                evidence_id="E2",
            ),
            TemporalObservation(
                id="unresolved",
                role="event",
                raw_value="2023-01-01",
                normalized_start="2023-01-01",
                normalized_end="2023-01-01",
                precision="day",
                basis="manifest_declared",
                source_id="S1",
                evidence_id="E1",
                status="unresolved",
            ),
            TemporalObservation(
                id="unselected_source_level",
                role="event",
                raw_value="2023-01-01",
                normalized_start="2023-01-01",
                normalized_end="2023-01-01",
                precision="day",
                basis="manifest_declared",
                source_id="S1",
            ),
        ],
    )
    evidence = Evidence(
        id="E1",
        claim_id="C1",
        source_id="S1",
        quote="无明确文本日期",
        stance="neutral",
        extraction_method="test",
        temporal_observation_ids=["selected", "foreign", "unresolved"],
    )

    events = TimelineTool().extract_events([evidence], sources={"S1": source})

    assert [event.observation_id for event in events] == ["selected"]


def test_selected_source_level_observation_is_accepted():
    source = Source(
        id="S1",
        title="Source",
        locator="fixture://source",
        temporal_observations=[
            TemporalObservation(
                id="source_level",
                role="publication",
                raw_value="2025-02-01",
                normalized_start="2025-02-01",
                normalized_end="2025-02-01",
                precision="day",
                basis="manifest_declared",
                source_id="S1",
            )
        ],
    )
    evidence = Evidence(
        id="E1",
        claim_id="C1",
        source_id="S1",
        quote="无明确文本日期",
        stance="neutral",
        extraction_method="test",
        temporal_observation_ids=["source_level"],
    )

    events = TimelineTool().extract_events([evidence], sources={"S1": source})

    assert [event.observation_id for event in events] == ["source_level"]
