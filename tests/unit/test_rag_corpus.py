from truthforge.services.config import load_settings
from truthforge.services.source_manifest import load_source_manifest
from truthforge.tools.rag import RagTool


def test_source_manifest_hashes_match_stored_snapshots():
    settings = load_settings()
    manifest = load_source_manifest(settings.code_root)

    assert manifest.verify() == []
    assert "S_APPLE_CHARGE" in manifest.entries
    assert manifest.entries["S_USFA_BATTERY"].is_valid_snapshot is True
    assert manifest.entries["S_CPSC_BATTERIES"].is_valid_snapshot is True
    assert manifest.entries["S_GOOGLE_PIXEL_CHARGING"].is_valid_snapshot is True
    assert manifest.entries["S_SAMSUNG_BATTERY_CARE"].is_valid_snapshot is True


def test_rag_indexes_only_manifest_backed_markdown_sources(tmp_path):
    settings = load_settings()
    tool = RagTool(tmp_path / "chroma", settings.code_root)

    indexed = tool.index_documents()
    result = tool.search("手机整夜充电 充满后 停止充电", top_k=4)

    assert indexed >= 10
    assert result.status == "ok"
    assert result.items
    assert all(item.source.id.startswith("S_") for item in result.items)
    assert all(
        item.source.id != "S_USFA_BATTERY.pdf" for item in result.items
    )


def test_rag_excludes_interactive_comment_threads_from_retrieval(tmp_path):
    settings = load_settings()
    tool = RagTool(tmp_path / "chroma", settings.code_root)
    tool.index_documents()

    result = tool.search(
        "只要扫描二维码，银行卡里的钱就会被自动转走",
        top_k=1,
        allowed_source_ids={"S_FTC_QR"},
    )

    assert result.status == "ok"
    assert result.items[0].source.id == "S_FTC_QR"
    assert "scan the QR code" in result.items[0].quote
    assert "spoofed site" in result.items[0].quote
    assert "Ruben D. Porter" not in result.items[0].quote


def test_rag_retrieves_manifest_backed_government_sources(tmp_path):
    settings = load_settings()
    tool = RagTool(tmp_path / "chroma", settings.code_root)
    tool.index_documents()

    result = tool.search(
        "lithium ion battery charger overheating fire safety",
        top_k=8,
        allowed_source_ids={"S_USFA_BATTERY", "S_CPSC_BATTERIES"},
    )

    assert result.status == "ok"
    assert {item.source.id for item in result.items} == {"S_USFA_BATTERY", "S_CPSC_BATTERIES"}


def test_rag_rejects_unrelated_top_k_candidates(tmp_path):
    settings = load_settings()
    tool = RagTool(tmp_path / "chroma", settings.code_root)
    tool.index_documents()

    result = tool.search("我听说肉松都是棉絮做的，这是真的吗？", top_k=4)

    assert result.status == "empty"
    assert result.error_code == "no_topical_match"
    assert result.items == []


def test_rag_respects_case_source_allowlist(tmp_path):
    settings = load_settings()
    tool = RagTool(tmp_path / "chroma", settings.code_root)
    tool.index_documents()

    result = tool.search(
        "手机整夜充电 充满后 停止充电",
        top_k=4,
        allowed_source_ids={"S_APPLE_CHARGE", "S_SAMSUNG_CHARGING"},
    )

    assert result.items
    assert {item.source.id for item in result.items} <= {
        "S_APPLE_CHARGE",
        "S_SAMSUNG_CHARGING",
    }
