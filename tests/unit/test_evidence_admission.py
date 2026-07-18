from truthforge.agents.evidence_admission import EvidenceAdmissionAgent
from truthforge.models.domain import Claim, Source, ToolItem


def _item(source: Source, quote: str) -> ToolItem:
    return ToolItem(source=source, quote=quote, stance="against")


def test_government_source_does_not_cover_manufacturer_charging_requirement():
    claim = Claim(
        id="C1",
        text="手机整夜充电一定会爆炸",
        claim_type="因果判断",
        required_evidence=["厂商充电管理资料"],
    )
    item = _item(
        Source(
            id="S_CPSC_BATTERIES",
            title="Battery charge-control guidance",
            locator="https://example.test/cpsc",
            source_type="government",
        ),
        "Battery charge control can reduce charging risks.",
    )

    covered = EvidenceAdmissionAgent._covered_requirement_ids(
        claim, item, decision="direct_evidence"
    )

    assert covered == []


def test_repost_does_not_cover_original_report_requirement():
    claim = Claim(
        id="C1",
        text="这条新闻是今天发生的吗",
        claim_type="事实判断",
        requirements=[
            {"text": "原始报道的发生或发布日期", "kind": "required_evidence"},
            {"text": "转发日期与原事件日期的关系", "kind": "condition"},
        ],
    )
    item = _item(
        Source(
            id="S_E02_REPOST",
            title="Controlled later repost",
            locator="fixture://old-news/repost-2025",
            source_type="evaluation_fixture",
            is_original=False,
            canonical_source_id="S_E02_ORIGINAL_NEWS",
        ),
        "The 2025 repost describes the 2023 incident as if it had just happened.",
    )

    covered = EvidenceAdmissionAgent._covered_requirement_ids(
        claim, item, decision="direct_evidence"
    )

    assert covered == [claim.requirements[1].id]
