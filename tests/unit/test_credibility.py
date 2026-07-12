from pathlib import Path

from truthforge.models.domain import Source
from truthforge.tools.credibility import CredibilityTool


def test_anonymous_source_is_scored_lower_than_official_source():
    rules = Path(__file__).resolve().parents[2] / "config" / "source_rules.yaml"
    tool = CredibilityTool(rules)
    official = tool.assess(
        "E1",
        Source(
            id="S1",
            title="Official",
            locator="https://example.test/official",
            source_type="official",
            published_at="2025-01-01",
            is_original=True,
            has_original_link=True,
        ),
    )
    anonymous = tool.assess(
        "E2",
        Source(
            id="S2",
            title="Screenshot",
            locator="local://screenshot",
            source_type="anonymous_screenshot",
            is_anonymous=True,
        ),
    )
    assert official.score > anonymous.score
    assert anonymous.level == "low"
