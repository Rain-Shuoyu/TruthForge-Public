import shutil
import zipfile
from pathlib import Path

import pytest

from scripts.verify_submission import SUBMISSION_APP_DIR, verify_archive

REPOSITORY_ROOT = Path(__file__).parents[2]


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
    submission_app = staging / SUBMISSION_APP_DIR
    submission_app.mkdir(parents=True)
    for relative in REQUIRED_FILES:
        source = REPOSITORY_ROOT / relative
        destination = submission_app / relative
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, destination)
    shutil.copytree(
        REPOSITORY_ROOT / "truthforge",
        submission_app / "truthforge",
        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
    )
    shutil.copytree(
        REPOSITORY_ROOT / "data" / "source_snapshots", submission_app / "data" / "source_snapshots"
    )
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


def test_submission_archive_rejects_a_flat_repository_layout(tmp_path):
    staging = tmp_path / "flat"
    staging.mkdir()
    (staging / "README.md").write_text("flat", encoding="utf-8")
    (staging / "实验报告.pdf").write_bytes(b"placeholder report")
    archive = tmp_path / "flat.zip"
    with zipfile.ZipFile(archive, "w") as output:
        for path in staging.iterdir():
            output.write(path, path.name)

    with pytest.raises(SystemExit, match="根目录"):
        verify_archive(archive)


def test_submission_archive_rejects_generated_or_secret_files(tmp_path):
    archive = _archive(tmp_path, extra={f"{SUBMISSION_APP_DIR}/.env": "TOKEN=secret"})

    with pytest.raises(SystemExit, match="禁止"):
        verify_archive(archive)


def test_submission_archive_rejects_absolute_paths(tmp_path):
    archive = _archive(tmp_path, extra={f"{SUBMISSION_APP_DIR}/notes.txt": "/Users/example/private"})

    with pytest.raises(SystemExit, match="绝对路径"):
        verify_archive(archive)
