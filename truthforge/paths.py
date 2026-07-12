"""Canonical paths for the TruthForge repository."""

from pathlib import Path

REPOSITORY_ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = REPOSITORY_ROOT / "config"
DATA_DIR = REPOSITORY_ROOT / "data"
OUTPUTS_DIR = REPOSITORY_ROOT / "outputs"
