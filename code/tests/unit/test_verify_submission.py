import shutil
import zipfile
from pathlib import Path

import pytest

from scripts.verify_submission import verify_archive

CODE_ROOT = Path(__file__).parents[2]


REQUIRED_FILES = [
    "README.md",
    "environment.yml",
    "requirements.txt",
    "data/source_manifest.yaml",
    "data/eval_cases/frozen_cases.json",
    "scripts/init_data.py",
    "scripts/run_eval.py",
    "scripts/verify_corpus.py",
    "scripts/verify_submission.py",
]


def _archive(tmp_path, *, extra: dict[str, str] | None = None):
    staging = tmp_path / "submission"
    code = staging / "code"
    code.mkdir(parents=True)
    for relative in REQUIRED_FILES:
        source = CODE_ROOT / relative
        destination = code / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    shutil.copytree(
        CODE_ROOT / "truthforge",
        code / "truthforge",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copytree(CODE_ROOT / "data" / "source_snapshots", code / "data" / "source_snapshots")
    (staging / "实验报告.pdf").write_bytes(b"placeholder report")
    for relative, content in (extra or {}).items():
        destination = staging / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")
    archive = tmp_path / "submission.zip"
    with zipfile.ZipFile(archive, "w") as output:
        for path in staging.rglob("*"):
            if path.is_file():
                output.write(path, path.relative_to(staging))
    return archive


def test_submission_archive_accepts_required_structure_and_manifest(tmp_path):
    verify_archive(_archive(tmp_path))


def test_submission_archive_rejects_generated_or_secret_files(tmp_path):
    archive = _archive(tmp_path, extra={"code/.env": "TOKEN=secret"})

    with pytest.raises(SystemExit, match="禁止"):
        verify_archive(archive)


def test_submission_archive_rejects_absolute_paths(tmp_path):
    archive = _archive(tmp_path, extra={"code/notes.txt": "/Users/example/private"})

    with pytest.raises(SystemExit, match="绝对路径"):
        verify_archive(archive)
