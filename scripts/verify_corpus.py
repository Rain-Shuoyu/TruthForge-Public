"""Validate the curated source corpus before indexing."""

from __future__ import annotations

import sys
from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPOSITORY_ROOT))

from truthforge.services.source_manifest import load_source_manifest  # noqa: E402

if __name__ == "__main__":
    manifest = load_source_manifest(REPOSITORY_ROOT)
    errors = manifest.verify()
    if errors:
        raise SystemExit("\n".join(errors))
    valid = manifest.valid_entries()
    print(f"verified {len(valid)} stored source snapshots")
