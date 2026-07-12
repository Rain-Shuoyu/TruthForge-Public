"""Short-term LangGraph checkpoint configuration."""

from __future__ import annotations

import sqlite3
from pathlib import Path


def create_checkpointer(db_path: Path):
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver
    except ImportError as error:
        raise RuntimeError("Install langgraph-checkpoint-sqlite to enable checkpoints") from error
    db_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(db_path, check_same_thread=False)
    return SqliteSaver(connection)
