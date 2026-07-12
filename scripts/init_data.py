"""Initialize curated RAG documents and seeded long-term case memory."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT))

from truthforge.memory import initialize_data  # noqa: E402
from truthforge.services.config import load_settings  # noqa: E402

if __name__ == "__main__":
    print(json.dumps(initialize_data(load_settings()), ensure_ascii=False, indent=2))
