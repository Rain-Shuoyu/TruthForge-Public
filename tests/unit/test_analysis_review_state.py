from types import SimpleNamespace

from truthforge.graph.nodes.analysis import _upsert_review, make_credibility_node
from truthforge.models.domain import AgentReview, Evidence, Source


def test_upsert_review_replaces_previous_review_from_same_agent():
    previous = AgentReview(agent_id="credibility", summary="旧评估", affected_claim_ids=["C1"])
    current = AgentReview(agent_id="credibility", summary="新评估", affected_claim_ids=["C1", "C2"])
    unrelated = AgentReview(agent_id="timeline", summary="时间线评估", affected_claim_ids=["C1"])

    reviews = _upsert_review([previous, unrelated], current)

    assert reviews == [unrelated, current]


class _CredibilityTool:
    def assess(self, evidence_id, source):
        return SimpleNamespace(evidence_id=evidence_id, source_id=source.id)


class _CredibilityAgent:
    def review(self, _assessments, *, fake_model):
        return AgentReview(agent_id="credibility", summary="修订后评估")


class _Logger:
    def emit(self, *_args, **_kwargs):
        return None


def test_credibility_node_replaces_stale_review_after_revision():
    source = Source(id="S1", title="Source", locator="fixture://source")
    evidence = Evidence(
        id="E1",
        claim_id="C1",
        source_id="S1",
        quote="可追溯材料",
        stance="against",
        extraction_method="test",
    )
    stale = AgentReview(agent_id="credibility", summary="旧评估")
    state = {
        "sources": {"S1": source},
        "evidence_pool": [evidence],
        "agent_reviews": [stale],
        "run_options": {"fake_model": True},
        "warnings": [],
    }
    deps = SimpleNamespace(
        credibility_tool=_CredibilityTool(), credibility_agent=_CredibilityAgent(), logger=_Logger()
    )

    update = make_credibility_node(deps)(state)

    assert update["agent_reviews"] == [
        AgentReview(agent_id="credibility", summary="修订后评估", affected_claim_ids=["C1"])
    ]
