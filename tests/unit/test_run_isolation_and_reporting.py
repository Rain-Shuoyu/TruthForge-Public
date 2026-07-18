import pytest

from truthforge.agents.explanation import ExplanationAgent
from truthforge.application.runner import _initial_controls
from truthforge.graph.nodes.initialization import make_initialize_run
from truthforge.graph.nodes.reporting import _normalize_conclusions
from truthforge.models.domain import (
    Claim,
    ClaimSet,
    ClaimVerdict,
    Evidence,
    EvidenceExcerpt,
    KeyConclusion,
    Verdict,
)


def _verdict() -> Verdict:
    return Verdict(
        label="部分真实",
        confidence=0.7,
        reasoning_summary="测试裁决。",
        claim_results=[
            ClaimVerdict(
                claim_id="C1",
                label="基本不实",
                confidence=0.8,
                rationale="第一条主张的保守理由。",
                evidence_ids=["E1"],
            ),
            ClaimVerdict(
                claim_id="C2",
                label="缺乏证据",
                confidence=0.3,
                rationale="第二条主张仍缺少可追溯证据。",
            ),
        ],
        unresolved_claim_ids=["C2"],
    )


def test_explanation_agent_receives_full_text_only_for_final_citations(monkeypatch):
    verdict = Verdict(
        label="基本不实",
        confidence=0.7,
        reasoning_summary="测试结论。",
        claim_results=[
            ClaimVerdict(
                claim_id="C1",
                label="基本不实",
                confidence=0.7,
                rationale="测试结论。",
                evidence_ids=["E1"],
            )
        ],
    )
    cited = Evidence(
        id="E1",
        claim_id="C1",
        source_id="S1",
        quote="A" * 400,
        stance="against",
        extraction_method="rag",
    )
    uncited = Evidence(
        id="E2",
        claim_id="C1",
        source_id="S1",
        quote="不应发送给解释模型。",
        stance="neutral",
        extraction_method="rag",
    )
    captured = {}

    def call(self, schema, payload, *, input_refs):
        captured["payload"] = payload
        captured["input_refs"] = input_refs
        return schema.model_validate(payload["fixture"])

    monkeypatch.setattr(ExplanationAgent, "_call", call)
    agent = ExplanationAgent.__new__(ExplanationAgent)

    agent.write(verdict, [cited, uncited], {"C1": ["E1", "E2"]}, fake_model=True)

    assert captured["input_refs"] == ["E1"]
    assert captured["payload"]["evidence"] == [
        {"id": "E1", "claim_id": "C1", "quote": "A" * 400, "fact_ids": []}
    ]


    with pytest.raises(ValueError, match="claim IDs must be unique"):
        ClaimSet(
            claims=[
                Claim(id="C1", text="第一条待核查主张", claim_type="事实判断"),
                Claim(id="C1", text="第二条待核查主张", claim_type="事实判断"),
            ]
        )


def test_initial_controls_reject_identity_and_evidence_injection():
    with pytest.raises(ValueError, match="only available in evaluation mode"):
        _initial_controls({"forced_web_calls": {"C1": 1}}, evaluation_mode=False)

    with pytest.raises(ValueError, match="unsupported keys"):
        _initial_controls(
            {"run_id": "injected", "evidence_pool": ["injected"]}, evaluation_mode=True
        )

    assert _initial_controls(
        {"forced_web_calls": {"C1": 1}, "web_calls": {"C1": 1}}, evaluation_mode=True
    ) == {"forced_web_calls": {"C1": 1}, "web_calls": {"C1": 1}}


def test_initialize_run_resets_prior_run_state_but_preserves_controls():
    state = {
        "web_calls": {"C1": 1},
        "forced_web_calls": {"C1": 1},
        "evidence_finished_claim_ids": ["C1"],
        "forced_evidence_claim_ids": ["C1"],
        "evidence_pool": ["old evidence"],
        "sources": {"S1": "old source"},
        "key_conclusions": ["old conclusion"],
        "red_team_issues": ["old issue"],
        "warnings": ["old warning"],
    }

    initialized = make_initialize_run()(state)

    assert initialized["web_calls"] == {"C1": 1}
    assert initialized["forced_web_calls"] == {"C1": 1}
    assert initialized["evidence_finished_claim_ids"] == ["C1"]
    assert initialized["forced_evidence_claim_ids"] == ["C1"]
    assert initialized["evidence_pool"] == []
    assert initialized["sources"] == {}
    assert initialized["key_conclusions"] == []
    assert initialized["red_team_issues"] == []
    assert initialized["warnings"] == []


def test_normalization_adds_omitted_claim_and_removes_duplicates():
    verdict = _verdict()
    model_conclusions = [
        KeyConclusion(
            conclusion_id="Kexternal1",
            claim_id="C1",
            text="模型文本一。",
            evidence_ids=["E999"],
            support_status="supported",
        ),
        KeyConclusion(
            conclusion_id="Kexternal2",
            claim_id="C1",
            text="模型文本二。",
            evidence_ids=["E1"],
            support_status="supported",
        ),
    ]

    evidence = Evidence(
        id="E1",
        claim_id="C1",
        source_id="S1",
        quote="可追溯的原文摘录。",
        stance="against",
        extraction_method="rag",
    )
    conclusions = _normalize_conclusions(
        model_conclusions, verdict, {"C1": ["E1"], "C2": []}, [evidence]
    )

    assert [(item.conclusion_id, item.claim_id) for item in conclusions] == [
        ("K001", "C1"),
        ("K002", "C2"),
    ]
    assert conclusions[0].evidence_ids == ["E1"]
    assert conclusions[0].text == "第一条主张的保守理由。"
    assert conclusions[1].support_status == "insufficient_evidence"
    assert conclusions[1].text == "第二条主张仍缺少可追溯证据。"


def test_normalization_retains_only_verbatim_excerpts_from_final_citations():
    verdict = Verdict(
        label="基本不实",
        confidence=0.7,
        reasoning_summary="测试结论。",
        claim_results=[
            ClaimVerdict(
                claim_id="C1",
                label="基本不实",
                confidence=0.7,
                rationale="测试结论。",
                evidence_ids=["E1"],
            )
        ],
    )
    evidence = Evidence(
        id="E1",
        claim_id="C1",
        source_id="S1",
        quote="可追溯的原文摘录。",
        stance="against",
        extraction_method="rag",
    )
    model_conclusion = KeyConclusion(
        conclusion_id="K1",
        claim_id="C1",
        text="模型文本。",
        evidence_ids=["E1"],
        evidence_excerpts=[
            EvidenceExcerpt(evidence_id="E1", text="可追溯的原文摘录。"),
            EvidenceExcerpt(evidence_id="E1", text="虚构内容。"),
        ],
        support_status="supported",
    )

    conclusions = _normalize_conclusions([model_conclusion], verdict, {"C1": ["E1"]}, [evidence])

    assert conclusions[0].evidence_excerpts == [
        EvidenceExcerpt(evidence_id="E1", text="可追溯的原文摘录。")
    ]
