"""Run a small frozen offline evaluation set."""

from __future__ import annotations

import json
import sys
from pathlib import Path

CODE_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(CODE_ROOT))

from main import run  # noqa: E402
from truthforge.services.config import load_settings  # noqa: E402

if __name__ == "__main__":
    settings = load_settings()
    cases = json.loads(
        (settings.code_root / "data" / "eval_cases" / "frozen_cases.json").read_text(
            encoding="utf-8"
        )
    )
    rows = []
    for case in cases:
        result = run(
            case["query"], case_key=case.get("case_key"), search_mode="cache", fake_model=True
        )
        label = result["final_verdict"]["label"]
        report = result["full_report"]
        rows.append(
            {
                "id": case["id"],
                "label": label,
                "label_accepted": label in case["expected_labels"],
                "required_facts_present": all(
                    fragment in report for fragment in case["required_fact_fragments"]
                ),
                "evidence_count": len(result["evidence_pool"]),
                "memory_hit_count": len(result["memory_hits"]),
                "status": result["status"],
            }
        )
    report_path = settings.code_root / "outputs" / "reports" / "evaluation.json"
    report_path.write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rows, ensure_ascii=False, indent=2))
