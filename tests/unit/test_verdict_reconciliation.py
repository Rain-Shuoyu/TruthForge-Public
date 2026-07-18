import hashlib

from truthforge.agents.verdict import VerdictAgent
from truthforge.models.domain import (
    Claim,
    CredibilityAssessment,
    Evidence,
    RedTeamIssue,
    Source,
    TimelineConflict,
)


def _source() -> Source:
    return Source(
        id="S1",
        title="可追溯来源",
        locator="https://example.test/source",
        snapshot_status="stored",
    )


def _evidence(*, evidence_id="E1", stance="against") -> Evidence:
    quote = f"可追溯的直接材料：{evidence_id}。"
    return Evidence(
        id=evidence_id,
        claim_id="C1",
        source_id="S1",
        quote=quote,
        stance=stance,
        directness=0.8,
        relevance=0.8,
        extraction_method="rag",
        status="valid",
        content_hash=f"sha256:{hashlib.sha256(quote.encode()).hexdigest()}",
    )


def _assessment(evidence_id="E1") -> CredibilityAssessment:
    return CredibilityAssessment(
        evidence_id=evidence_id,
        source_id="S1",
        score=0.7,
        level="medium",
        reason="可追溯来源",
    )


class _CitationGuard:
    def allowed_evidence_by_claim(self, evidence_pool, _sources):
        return {"C1": [item.id for item in evidence_pool if item.status == "valid"]}


def _agent(monkeypatch, result: dict):
    def call(self, schema, _payload, *, input_refs):
        return schema.model_validate(result)

    monkeypatch.setattr(VerdictAgent, "_call", call)
    return VerdictAgent.__new__(VerdictAgent)


def _model_result(*, label="基本不实", evidence_ids=None):
    return {
        "label": label,
        "confidence": 0.9,
        "reasoning_summary": "模型裁决。",
        "claim_results": [
            {
                "claim_id": "C1",
                "label": label,
                "confidence": 0.9,
                "rationale": "材料支持条件化判断。",
                "evidence_ids": evidence_ids if evidence_ids is not None else ["E1"],
                "missing_evidence": [],
            }
        ],
    }


def _decide(agent, claim, evidence, *, conflicts=None, issues=None):
    return agent.decide(
        [claim],
        evidence,
        [_assessment(item.id) for item in evidence],
        [],
        conflicts or [],
        [],
        issues or [],
        {"S1": _source()},
        citation_guard=_CitationGuard(),
        fake_model=False,
        is_revision=bool(issues),
    )


def test_declared_missing_evidence_caps_decisive_confidence(monkeypatch):
    claim = Claim(id="C1", text="待核查主张", claim_type="事实判断")
    result = _model_result()
    result["claim_results"][0]["missing_evidence"] = ["官方调查报告"]
    agent = _agent(monkeypatch, result)

    verdict = _decide(agent, claim, [_evidence()])

    claim_result = verdict.claim_results[0]
    assert claim_result.label == "基本不实"
    assert claim_result.missing_evidence == ["官方调查报告"]
    assert claim_result.confidence <= 0.7
    assert verdict.confidence <= 0.7


    claim = Claim(
        id="C1",
        text="饮用食醋一定可以软化人体血管",
        claim_type="因果判断",
        required_evidence=["随机对照试验", "长期随访"],
        conditions=["醋的种类和剂量"],
    )
    agent = _agent(monkeypatch, _model_result())

    verdict = _decide(agent, claim, [_evidence()])

    result = verdict.claim_results[0]
    assert result.label == "基本不实"
    assert result.evidence_ids == ["E1"]
    assert result.missing_evidence == []
    assert verdict.unresolved_claim_ids == []


def test_cited_neutral_evidence_uses_final_label_for_confidence(monkeypatch):
    claim = Claim(id="C1", text="待核查主张", claim_type="事实判断")
    agent = _agent(monkeypatch, _model_result(label="误导性表述"))

    verdict = _decide(agent, claim, [_evidence(stance="neutral")])

    result = verdict.claim_results[0]
    assert result.evidence_ids == ["E1"]
    assert result.confidence > 0.15


def test_decisive_model_verdict_without_allowed_citation_downgrades(monkeypatch):
    claim = Claim(id="C1", text="待核查主张", claim_type="事实判断")
    agent = _agent(monkeypatch, _model_result(evidence_ids=["E999"]))

    verdict = _decide(agent, claim, [_evidence()])

    result = verdict.claim_results[0]
    assert result.label == "缺乏证据"
    assert result.confidence <= 0.45
    assert result.evidence_ids == ["E1"]


def test_missing_or_duplicate_claim_result_fails_closed(monkeypatch):
    claim = Claim(id="C1", text="待核查主张", claim_type="事实判断")
    agent = _agent(
        monkeypatch,
        {
            "label": "基本不实",
            "confidence": 0.9,
            "reasoning_summary": "模型遗漏结论。",
            "claim_results": [],
        },
    )

    verdict = _decide(agent, claim, [_evidence()])

    assert verdict.claim_results[0].label == "缺乏证据"
    assert verdict.claim_results[0].evidence_ids == ["E1"]


def test_high_severity_timeline_conflict_reduces_confidence(monkeypatch):
    claim = Claim(id="C1", text="待核查主张", claim_type="事实判断")
    agent = _agent(monkeypatch, _model_result())
    baseline = _decide(agent, claim, [_evidence()])
    conflict = TimelineConflict(
        id="T1",
        claim_id="C1",
        conflict_type="old_news_repost",
        description="时间线冲突。",
        severity="high",
    )

    penalized = _decide(agent, claim, [_evidence()], conflicts=[conflict])

    assert penalized.claim_results[0].confidence == max(
        0.2, round(baseline.claim_results[0].confidence - 0.1, 2)
    )


def test_pending_high_severity_red_team_feedback_reduces_confidence(monkeypatch):
    claim = Claim(id="C1", text="待核查主张", claim_type="事实判断")
    agent = _agent(monkeypatch, _model_result())
    baseline = _decide(agent, claim, [_evidence()])
    issue = RedTeamIssue(
        id="RT1",
        category="overconfidence",
        description="结论需要保留关键条件。",
        severity="high",
        claim_id="C1",
        recommended_route="verdict",
        resolution="pending",
    )

    penalized = _decide(agent, claim, [_evidence()], issues=[issue])

    assert penalized.claim_results[0].confidence == max(
        0.2, round(baseline.claim_results[0].confidence - 0.1, 2)
    )
