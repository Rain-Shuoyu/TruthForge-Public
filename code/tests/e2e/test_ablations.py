from pathlib import Path

from scripts.run_eval import PROFILES, evaluate


def test_frozen_ablations_write_a_complete_result_matrix():
    rows, summary, metadata = evaluate()

    assert len(rows) == 24
    assert {row["profile"] for row in rows} == set(PROFILES)
    assert all(row["citation_complete"] for row in rows)
    assert all(row["status"] == "completed" for row in rows)
    assert sum(row["fact_coverage"] is None for row in rows) == len(PROFILES)
    assert all(
        row["fact_coverage"] is None or 0 <= row["fact_coverage"] <= 1 for row in rows
    )
    assert len(summary) == len(PROFILES)
    assert all(row["case_count"] == 6 for row in summary)
    assert all(row["fact_coverage_case_count"] == 5 for row in summary)
    assert metadata["protocol_version"] == "6-case-v2"
    assert metadata["fixture_count"] == 6
    assert metadata["execution_conditions"]["model_name"] == "fake"
    assert metadata["execution_conditions"]["search_mode"] == "cache"
    assert Path("outputs/eval/metadata.json").exists()
