from main import run


def test_first_evidence_action_uses_rag_when_live_model_prefers_web(monkeypatch):
    from truthforge.agents.evidence import EvidenceAgent
    from truthforge.models.domain import EvidenceAction

    def choose_web(self, claim, **_kwargs):
        return EvidenceAction(
            action="web_search",
            claim_id=claim.id,
            query=claim.text,
            action_reason="live model requested web search",
        )

    monkeypatch.setattr(EvidenceAgent, "plan", choose_web)
    result = run(
        "手机整夜充电一定会爆炸吗？",
        case_key="battery_overnight",
        search_mode="cache",
        fake_model=True,
    )

    assert any(item["extraction_method"] == "rag" for item in result["evidence_pool"])
    assert result["citation_guard_passed"] is True
