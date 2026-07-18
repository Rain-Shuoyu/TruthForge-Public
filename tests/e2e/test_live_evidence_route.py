import hashlib
from pathlib import Path
from types import SimpleNamespace

from main import run
from truthforge.agents.claim import ClaimAgent
from truthforge.agents.evidence import EvidenceAgent
from truthforge.agents.red_team import RedTeamAgent
from truthforge.graph.nodes.retrieval import _new_claim_evidence, _retarget_forced_query
from truthforge.models.domain import (
    Claim,
    ClaimSet,
    EvidenceAction,
    RedTeamIssue,
    Source,
    ToolItem,
    ToolResult,
)
from truthforge.tools.rag import RagTool
from truthforge.tools.vector import topic_match
from truthforge.tools.web_search import WebSearchTool


def _web_result(*items):
    return ToolResult(
        tool_call_id="search-1",
        tool_name="web_search",
        status="ok",
        input_summary="最新事故今天刚刚发生",
        items=list(items),
    )


def _item(index):
    return ToolItem(
        source=Source(
            id=f"web_{index}",
            title=f"事故报告 Source {index}",
            locator=f"https://example.test/{index}",
            provider="tavily",
        ),
        quote=f"某事故今天刚刚发生的调查报告 {index}",
        stance="neutral",
        retrieval_reason="topic_groups:安全事故,今天",
    )


def _extract(source, text):
    return ToolResult(
        tool_call_id=f"extract-{source.id}",
        tool_name="text_extract",
        status="ok",
        input_summary=source.locator,
        items=[ToolItem(source=source, quote=text, stance="neutral", directness=0.8)],
    )



def test_retrieval_attempt_counts_only_current_claim_evidence():
    first = SimpleNamespace(id="E1", claim_id="C1")
    second = SimpleNamespace(id="E2", claim_id="C2")
    duplicate = SimpleNamespace(id="E3", claim_id="C2")

    assert _new_claim_evidence([first, second, duplicate], "C2", {"E3"}) == [second]



def test_direct_evidence_does_not_require_every_retrieval_hint(monkeypatch):
    claim = Claim(
        id="C1",
        text="手机整夜充电一定会爆炸",
        claim_type="因果判断",
        requirements=[
            {"text": "厂商充电管理资料", "kind": "required_evidence"},
            {"text": "过热、损坏或非合规充电条件下的风险资料", "kind": "condition"},
        ],
    )

    def claim_run(self, _user_query, *, fake_model):
        return ClaimSet(claims=[claim])

    def rag_search(self, query, **_kwargs):
        quote = RagTool._chunks(
            RagTool._retrievable_text(
                (Path(__file__).parents[2] / "data/source_snapshots/S_APPLE_CHARGE.md").read_text(
                    encoding="utf-8"
                )
            )
        )[0]
        return ToolResult(
            tool_call_id="rag-charge-control",
            tool_name="rag_search",
            status="ok",
            input_summary=query,
            items=[
                ToolItem(
                    source=Source(
                        id="S_APPLE_CHARGE",
                        title="Charge and maintain your iPhone battery",
                        locator="https://support.apple.com/en-us/105105",
                        source_type="manufacturer_official",
                        publisher="Apple",
                    ),
                    quote=quote,
                    chunk_id="S_APPLE_CHARGE_CHUNK_001",
                    stance="against",
                    relevance=0.9,
                    directness=0.9,
                )
            ],
        )

    monkeypatch.setattr(ClaimAgent, "run", claim_run)
    monkeypatch.setattr("truthforge.tools.rag.RagTool.search", rag_search)
    result = run(
        "手机整夜充电一定会爆炸",
        case_key="battery_overnight",
        search_mode="cache",
        fake_model=True,
        profile="no_reflection",
        evaluation_mode=True,
    )

    admission = next(
        item
        for item in result["evidence_admissions"]
        if item["source_id"] == "S_APPLE_CHARGE" and item["decision"] == "direct_evidence"
    )
    assert admission["covered_claim_elements"] == ["当前主张的核心主题"]
    assert admission["covered_requirement_ids"] == []
    claim_result = result["final_verdict"]["claim_results"][0]
    assert claim_result["label"] == "误导性表述"
    assert claim_result["missing_evidence"] == []


    qr_source = Source(
        id="S_FTC_QR",
        title="QR code scams",
        locator="https://consumer.ftc.gov/consumer-alerts/2023/12/scanning-qr-code-you-need-know",
        source_type="government",
        publisher="FTC",
        snapshot_status="stored",
    )
    qr_item = ToolItem(
        source=qr_source,
        quote="Scammers use QR codes to lead people to harmful links that steal information.",
        stance="against",
        retrieval_reason="topic_groups:网络安全",
    )

    monkeypatch.setattr(
        "truthforge.tools.rag.RagTool.search",
        lambda *_args, **_kwargs: ToolResult(
            tool_call_id="rag-qr",
            tool_name="rag_search",
            status="ok",
            input_summary="陌生 WiFi 会导致银行卡密码被窃取",
            items=[qr_item],
        ),
    )
    monkeypatch.setattr(
        "truthforge.tools.web_search.WebSearchTool.search",
        lambda *_args, **_kwargs: ToolResult(
            tool_call_id="web-empty",
            tool_name="web_search",
            status="empty",
            input_summary="陌生 WiFi 会导致银行卡密码被窃取",
            error_code="no_topical_match",
        ),
    )

    result = run(
        "连接陌生WiFi会导致银行卡密码被窃取",
        case_key=None,
        search_mode="cache",
        fake_model=True,
        profile="no_reflection",
        evaluation_mode=True,
    )

    assert any(
        item["source_id"] == "S_FTC_QR" and item["decision"] == "irrelevant"
        for item in result["evidence_admissions"]
    )
    assert all(item["source_id"] != "S_FTC_QR" for item in result["evidence_pool"])
    assert all(not ids for ids in result["allowed_evidence_by_claim"].values())
    assert "FTC" not in result["full_report"]


def test_non_topical_web_candidate_is_not_persisted_or_registered(monkeypatch):
    candidate = ToolItem(
        source=Source(
            id="web_wifi_background",
            title="Public WiFi safety",
            locator="https://example.test/public-wifi",
            provider="tavily",
        ),
        quote="Public WiFi can create security concerns.",
        stance="neutral",
        raw_content="Public WiFi can create security concerns. " * 20,
        retrieval_reason="topic_groups:网络安全",
    )

    def persist(*_args, **_kwargs):
        raise AssertionError("a non-topical candidate must not be persisted")

    monkeypatch.setattr(
        "truthforge.tools.rag.RagTool.search",
        lambda *_args, **_kwargs: ToolResult(
            tool_call_id="rag-empty", tool_name="rag_search", status="empty", input_summary="query"
        ),
    )
    monkeypatch.setattr(
        "truthforge.tools.web_search.WebSearchTool.search",
        lambda *_args, **_kwargs: _web_result(candidate),
    )
    monkeypatch.setattr("truthforge.services.live_snapshot_store.LiveSnapshotStore.persist", persist)

    result = run(
        "连接陌生WiFi会导致银行卡密码被窃取",
        case_key=None,
        search_mode="live",
        fake_model=True,
        profile="no_reflection",
        evaluation_mode=True,
    )

    assert [item["decision"] for item in result["evidence_admissions"]] == ["irrelevant"]
    assert result["evidence_pool"] == []
    assert result["retrieval_outcomes"]["C1"]["last_attempt"]["error_code"] == "no_semantic_match"
    assert result["retrieval_outcomes"]["C1"]["last_attempt"]["semantic_decisions"] == {
        "direct_evidence": 0,
        "background_only": 0,
        "irrelevant": 1,
        "agent_error": 0,
        "binding_error": 0,
    }
    assert result["retrieval_candidates"] == [
        {
            "claim_id": "C1",
            "source_id": "web_wifi_background",
            "stage": "web_candidate",
            "title": "Public WiFi safety",
            "locator": "https://example.test/public-wifi",
            "publisher": None,
            "quote": "Public WiFi can create security concerns.",
            "content_hash": (
                "sha256:"
                + hashlib.sha256(b"Public WiFi can create security concerns.").hexdigest()
            ),
            "raw_content_hash": (
                "sha256:"
                + hashlib.sha256(
                    ("Public WiFi can create security concerns. " * 20).encode()
                ).hexdigest()
            ),
            "retrieval_reason": "topic_groups:网络安全",
        }
    ]


def test_topical_admission_does_not_depend_on_retired_model_agent(monkeypatch):
    candidate = _item(1)

    monkeypatch.setattr(
        "truthforge.tools.rag.RagTool.search",
        lambda *_args, **_kwargs: ToolResult(
            tool_call_id="rag-success",
            tool_name="rag_search",
            status="ok",
            input_summary="某事故今天刚刚发生",
            items=[candidate],
        ),
    )

    result = run(
        "某设备存在安全隐患，是真的吗？",
        case_key=None,
        search_mode="off",
        fake_model=True,
        profile="no_reflection",
        evaluation_mode=True,
    )

    assert result["evidence_pool"] == []
    assert result["evidence_admissions"][0]["decision"] == "irrelevant"
    assert "semantic_admission_error:RuntimeError" not in result["warnings"]


    query = "有人说便宜的米是塑料做的，这是真的吗？"

    rejected = topic_match(query, "便宜 means cheap or inexpensive.")
    admitted = topic_match(query, "食品检测确认该大米样本未检出塑料成分。")

    assert rejected.admitted is False
    assert "米" in rejected.reason or "塑料" in rejected.reason
    assert admitted.admitted is True
    assert "米" in admitted.reason and "塑料" in admitted.reason


def test_web_search_discards_non_topical_candidates(tmp_path):
    tool = WebSearchTool(tmp_path / "cache.json", provider=None)
    entries = [
        {
            "title": "便宜 - Wiktionary",
            "url": "https://example.test/cheap",
            "snippet": "便宜 means inexpensive.",
            "source_type": "unknown",
            "publisher": "example.test",
            "published_at": "",
            "provider": "tavily",
            "raw_content": "",
            "snapshot_path": "",
            "content_hash": "",
            "stance": "neutral",
        }
    ]

    result = tool._to_result("T1", "便宜的米是塑料做的", entries, False, 0.0)

    assert result.status == "empty"
    assert result.error_code == "no_topical_match"


def test_web_search_does_not_cache_rejected_candidates(tmp_path):
    tool = WebSearchTool(tmp_path / "cache.json", provider=None)
    tool.store_cache(
        "便宜的米是塑料做的",
        [
            {
                "title": "便宜 - Wiktionary",
                "url": "https://example.test/cheap",
                "snippet": "便宜 means inexpensive.",
            }
        ],
    )

    assert tool.cache_path.exists() is False


def test_web_route_persists_at_most_two_extracted_sources(monkeypatch):
    def search(self, *_args, **_kwargs):
        return _web_result(_item(1), _item(2), _item(3))

    def extract(self, source):
        return _extract(source, f"某事故今天刚刚发生的调查报告正文 {source.id}")

    monkeypatch.setattr("truthforge.tools.web_search.WebSearchTool.search", search)
    monkeypatch.setattr("truthforge.tools.text_extract.TextExtractTool.extract", extract)
    monkeypatch.setattr("truthforge.tools.rag.RagTool.search", lambda *_args, **_kwargs: ToolResult(
        tool_call_id="rag-1", tool_name="rag_search", status="empty", input_summary="query"
    ))
    from main import run

    result = run(
        "某事故今天刚刚发生，是真的吗？",
        case_key=None,
        search_mode="live",
        fake_model=True,
        evaluation_mode=True,
    )

    extracted = [item for item in result["evidence_pool"] if item["extraction_method"] == "text_extract"]
    assert len(extracted) == 2
    assert all(item["status"] == "valid" for item in extracted)
    assert len({item["source_id"] for item in extracted}) == 2


def test_tavily_raw_content_is_snapshotted_without_http_extraction(monkeypatch):
    def search(self, *_args, **_kwargs):
        return _web_result(
            _item(1).model_copy(
                update={"raw_content": "某事故今天刚刚发生的调查报告正文 " * 30}
            )
        )

    def extract(*_args, **_kwargs):
        raise AssertionError("provider raw content should not invoke HTTP extraction")

    monkeypatch.setattr("truthforge.tools.web_search.WebSearchTool.search", search)
    monkeypatch.setattr("truthforge.tools.text_extract.TextExtractTool.extract", extract)
    monkeypatch.setattr("truthforge.tools.rag.RagTool.search", lambda *_args, **_kwargs: ToolResult(
        tool_call_id="rag-1", tool_name="rag_search", status="empty", input_summary="query"
    ))
    from main import run

    result = run(
        "某事故今天刚刚发生，是真的吗？",
        case_key=None,
        search_mode="auto",
        fake_model=True,
        evaluation_mode=True,
    )

    assert any(
        item["extraction_method"] == "text_extract" and item["status"] == "valid"
        for item in result["evidence_pool"]
    )


def test_rejected_body_is_not_persisted_or_registered(monkeypatch):
    def search(self, *_args, **_kwargs):
        return _web_result(
            ToolItem(
                source=Source(
                    id="web_cheap",
                    title="便宜 - Wiktionary",
                    locator="https://example.test/cheap",
                    provider="tavily",
                ),
                quote="便宜 means inexpensive.",
                stance="neutral",
                retrieval_reason="test",
            )
        )

    def extract(self, source):
        return _extract(source, "便宜 means inexpensive.")

    def persist(*_args, **_kwargs):
        raise AssertionError("rejected body must not be persisted")

    monkeypatch.setattr("truthforge.tools.web_search.WebSearchTool.search", search)
    monkeypatch.setattr("truthforge.tools.text_extract.TextExtractTool.extract", extract)
    monkeypatch.setattr("truthforge.tools.rag.RagTool.search", lambda *_args, **_kwargs: ToolResult(
        tool_call_id="rag-1", tool_name="rag_search", status="empty", input_summary="query"
    ))
    monkeypatch.setattr("truthforge.services.live_snapshot_store.LiveSnapshotStore.persist", persist)
    from main import run

    result = run(
        "便宜的米是塑料做的，是真的吗？",
        case_key=None,
        search_mode="live",
        fake_model=True,
        evaluation_mode=True,
    )

    assert all(
        item["extraction_method"] != "text_extract" for item in result["evidence_pool"]
    )


def test_non_topical_extracted_body_is_not_persisted_or_registered(monkeypatch):
    candidate = ToolItem(
        source=Source(
            id="web_candidate_context",
            title="Candidate source",
            locator="https://example.test/context",
            provider="tavily",
        ),
        quote="大米塑料检测报告摘要。",
        stance="against",
        raw_content="正文只提供泛泛食品背景，不能验证当前说法。" * 20,
        retrieval_reason="topic_groups:米,塑料",
    )

    def persist(*_args, **_kwargs):
        raise AssertionError("a non-topical body must not be persisted")

    monkeypatch.setattr(
        "truthforge.tools.rag.RagTool.search",
        lambda *_args, **_kwargs: ToolResult(
            tool_call_id="rag-empty", tool_name="rag_search", status="empty", input_summary="query"
        ),
    )
    monkeypatch.setattr(
        "truthforge.tools.web_search.WebSearchTool.search",
        lambda *_args, **_kwargs: _web_result(candidate),
    )
    monkeypatch.setattr("truthforge.services.live_snapshot_store.LiveSnapshotStore.persist", persist)

    result = run(
        "便宜的米是塑料做的，是真的吗？",
        case_key=None,
        search_mode="live",
        fake_model=True,
        profile="no_reflection",
        evaluation_mode=True,
    )

    assert [item["decision"] for item in result["evidence_admissions"]] == [
        "direct_evidence",
        "irrelevant",
    ]
    assert result["evidence_pool"] == []


def test_topical_extracted_body_registers_only_extracted_content(monkeypatch):
    candidate = ToolItem(
        source=Source(
            id="web_candidate_body",
            title="Primary source",
            locator="https://example.test/primary",
            provider="tavily",
        ),
        quote="权威评估称大米样本未检出塑料成分。",
        stance="against",
        raw_content="权威评估正文直接讨论大米样本、检测方法和未发现塑料成分。" * 20,
        retrieval_reason="topic_groups:食品安全",
    )

    monkeypatch.setattr(
        "truthforge.tools.rag.RagTool.search",
        lambda *_args, **_kwargs: ToolResult(
            tool_call_id="rag-empty", tool_name="rag_search", status="empty", input_summary="query"
        ),
    )
    monkeypatch.setattr(
        "truthforge.tools.web_search.WebSearchTool.search",
        lambda *_args, **_kwargs: _web_result(candidate),
    )

    result = run(
        "便宜的米是塑料做的，是真的吗？",
        case_key=None,
        search_mode="live",
        fake_model=True,
        profile="no_reflection",
        evaluation_mode=True,
    )

    assert [item["decision"] for item in result["evidence_admissions"]] == [
        "direct_evidence",
        "direct_evidence",
    ]
    assert len(result["evidence_pool"]) == 1
    evidence = result["evidence_pool"][0]
    assert evidence["extraction_method"] == "text_extract"
    assert evidence["quote"] == candidate.raw_content
    assert evidence["semantic_admission"]["stage"] == "web_body"


def test_forced_query_retargets_repeated_search_with_a_condition():
    claim = type(
        "Claim",
        (),
        {
            "id": "C1",
            "text": "饮用食醋可以软化人体血管",
            "required_evidence": ["随机对照试验证明血管硬度改善"],
            "conditions": ["明确醋的种类、浓度和饮用量"],
        },
    )()
    action = EvidenceAction(
        action="web_search",
        claim_id="C1",
        query="饮用食醋可以软化人体血管 随机对照试验证明血管硬度改善",
        action_reason="重复查询",
    )
    issue = RedTeamIssue(
        id="RT1",
        category="missing_evidence",
        description="随机对照试验证明血管硬度改善",
        severity="high",
        claim_id="C1",
        recommended_route="evidence",
    )

    retargeted = _retarget_forced_query(claim, action, [action.query], [issue])

    assert retargeted.query != action.query
    assert "明确醋的种类、浓度和饮用量" in retargeted.query


def test_forced_evidence_pass_uses_separate_bounded_web_budget(monkeypatch):
    calls = []

    def plan(self, claim, **kwargs):
        if kwargs["forced_evidence_pass"]:
            return EvidenceAction(
                action="web_search",
                claim_id=claim.id,
                query=claim.text,
                action_reason="forced web evidence pass",
            )
        return EvidenceAction(
            action="finish",
            claim_id=claim.id,
            query=claim.text,
            action_reason="initial evidence pass complete",
        )

    def search(self, query, **_kwargs):
        calls.append(query)
        return ToolResult(
            tool_call_id=f"search-{len(calls)}",
            tool_name="web_search",
            status="empty",
            input_summary=query,
            error_code="no_topical_match",
        )

    monkeypatch.setattr(EvidenceAgent, "plan", plan)
    monkeypatch.setattr("truthforge.tools.web_search.WebSearchTool.search", search)
    result = run(
        "便宜的米是塑料做的，是真的吗？",
        case_key=None,
        search_mode="live",
        fake_model=True,
        profile="no_reflection",
        evaluation_mode=True,
        initial_state={
            "forced_evidence_claim_ids": ["C1"],
            "evidence_finished_claim_ids": ["C1"],
            "web_calls": {"C1": 1},
        },
    )

    assert len(calls) == 1
    assert result["evidence_finished_claim_ids"] == ["C1"]
    assert result["web_calls"]["C1"] == 1
    assert result["forced_web_calls"]["C1"] == 1
    assert result["forced_evidence_outcomes"]["C1"] == "no_topical_match"
    attempt = result["retrieval_outcomes"]["C1"]["last_attempt"]
    assert attempt["forced"] is True
    assert attempt["error_code"] == "no_topical_match"


def test_forced_evidence_pass_records_budget_block(monkeypatch):
    def fail_search(*_args, **_kwargs):
        raise AssertionError("forced retrieval must not invoke search after its dedicated budget is exhausted")

    monkeypatch.setattr("truthforge.tools.web_search.WebSearchTool.search", fail_search)
    result = run(
        "便宜的米是塑料做的，是真的吗？",
        case_key=None,
        search_mode="live",
        fake_model=True,
        profile="no_reflection",
        evaluation_mode=True,
        initial_state={
            "forced_evidence_claim_ids": ["C1"],
            "evidence_finished_claim_ids": ["C1"],
            "forced_web_calls": {"C1": 1},
        },
    )

    assert result["forced_evidence_outcomes"]["C1"] == "blocked_by_budget"
    assert result["retrieval_outcomes"]["C1"]["last_attempt"]["error_code"] == (
        "forced_web_budget_exhausted"
    )


def test_red_team_forced_pass_uses_budget_after_normal_web_budget_is_exhausted(monkeypatch):
    calls = []

    def search(self, query, **_kwargs):
        calls.append(query)
        return ToolResult(
            tool_call_id=f"search-{len(calls)}",
            tool_name="web_search",
            status="empty",
            input_summary=query,
            error_code="no_topical_match",
        )

    def challenge(self, claims, verdict, **_kwargs):
        if verdict.revision_summary:
            return []
        return [
            RedTeamIssue(
                id="RT1",
                category="missing_evidence",
                description="需要补充直接证据。",
                severity="high",
                claim_id=claims[0].id,
                recommended_route="evidence",
            )
        ]

    monkeypatch.setattr("truthforge.tools.web_search.WebSearchTool.search", search)
    monkeypatch.setattr(RedTeamAgent, "challenge", challenge)
    result = run(
        "便宜的米是塑料做的，是真的吗？",
        case_key=None,
        search_mode="live",
        fake_model=True,
        evaluation_mode=True,
    )

    assert len(calls) == 2
    assert result["web_calls"]["C1"] == 1
    assert result["forced_web_calls"]["C1"] == 1
    assert result["forced_evidence_outcomes"]["C1"] == "no_topical_match"
    attempts = result["retrieval_outcomes"]["C1"]["attempts"]
    assert [attempt["forced"] for attempt in attempts if attempt["action"] == "web_search"] == [
        False,
        True,
    ]
