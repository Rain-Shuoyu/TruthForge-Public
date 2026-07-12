from main import run


def test_rag_sufficient_path_skips_web_search():
    result = run(
        "网传手机整夜充电一定会爆炸，是真的吗？",
        case_key="battery_overnight",
        search_mode="cache",
        fake_model=True,
    )
    assert result["search_steps"]["C1"] == 1
    assert result["web_calls"] == {}


def test_timeline_claim_uses_cached_web_search_and_detects_old_news():
    result = run(
        "网传某安全事故今天刚刚发生，但引用报道日期为去年，是真的吗？",
        case_key="old_news_repost",
        search_mode="cache",
        fake_model=True,
    )
    assert result["web_calls"]["C1"] == 1
    assert result["timeline_conflicts"][0]["conflict_type"] == "old_news_repost"
    assert result["final_verdict"]["label"] == "基本不实"
    assert result["citation_guard_passed"] is True
    assert {"F_TIME_01", "F_TIME_02", "F_TIME_03"} <= {
        fact_id for evidence in result["evidence_pool"] for fact_id in evidence["fact_ids"]
    }
