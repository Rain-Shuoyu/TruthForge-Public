"""Initialize curated RAG documents and seeded long-term case memory."""

from __future__ import annotations

import json

from truthforge.memory import initialize_data
from truthforge.services.config import load_settings

if __name__ == "__main__":
    print(json.dumps(initialize_data(load_settings()), ensure_ascii=False, indent=2))
