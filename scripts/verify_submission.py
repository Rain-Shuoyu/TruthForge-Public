"""Verify required contents and integrity of a final TruthForge submission archive."""

from __future__ import annotations

import argparse
import re
import tempfile
import zipfile
from pathlib import Path, PurePosixPath

SUBMISSION_ROOT_ENTRIES = {"code", "实验报告.pdf"}
SUBMISSION_APP_DIR = "code"
REQUIRED_APP_FILES = {
    "README.md",
    "environment.yml",
    "requirements.txt",
    "data/source_manifest.yaml",
    "data/eval_cases/frozen_cases.json",
    "scripts/init_data.py",
    "scripts/run_eval.py",
    "scripts/verify_corpus.py",
    "scripts/verify_submission.py",
}
FORBIDDEN_NAMES = {".env", "id_rsa", ".DS_Store"}
FORBIDDEN_PARTS = {"__pycache__", ".pytest_cache", ".ruff_cache", "runtime", "logs", "reports"}
ABSOLUTE_PATH = re.compile(r"(?:^|[^A-Za-z0-9_])/(?:Users|home|tmp|var|private)/")


def _archive_paths(archive: zipfile.ZipFile) -> list[PurePosixPath]:
    return [PurePosixPath(name) for name in archive.namelist() if not name.endswith("/")]


def _validate_structure(paths: list[PurePosixPath]) -> list[str]:
    errors: list[str] = []
    roots = {path.parts[0] for path in paths if path.parts}
    if roots != SUBMISSION_ROOT_ENTRIES:
        errors.append("压缩包根目录必须且只能包含 code/ 和 实验报告.pdf")
    submission_app_paths = {
        path.as_posix().removeprefix(f"{SUBMISSION_APP_DIR}/")
        for path in paths
        if path.parts[0] == SUBMISSION_APP_DIR
    }
    missing = sorted(REQUIRED_APP_FILES - submission_app_paths)
    if missing:
        errors.append(f"压缩包缺少必要文件：{missing}")
    forbidden = [path.as_posix() for path in paths if path.name in FORBIDDEN_NAMES]
    forbidden.extend(
        path.as_posix() for path in paths if any(part in FORBIDDEN_PARTS for part in path.parts)
    )
    if forbidden:
        errors.append(f"压缩包包含禁止的敏感或生成文件：{sorted(set(forbidden))}")
    return errors


def _validate_contents(archive: zipfile.ZipFile, paths: list[PurePosixPath]) -> list[str]:
    errors: list[str] = []
    text_suffixes = {".py", ".md", ".yaml", ".yml", ".json", ".toml", ".txt"}
    for path in paths:
        if path.suffix not in text_suffixes:
            continue
        content = archive.read(path.as_posix()).decode("utf-8", errors="ignore")
        if ABSOLUTE_PATH.search(content):
            errors.append(f"压缩包包含本机绝对路径：{path.as_posix()}")
    return errors


def _validate_manifest(archive: zipfile.ZipFile) -> list[str]:
    with tempfile.TemporaryDirectory() as directory:
        destination = Path(directory)
        archive.extractall(destination)
        import sys

        sys.path.insert(0, str(destination / SUBMISSION_APP_DIR))
        from truthforge.services.source_manifest import load_source_manifest

        manifest = load_source_manifest(destination / SUBMISSION_APP_DIR)
        return manifest.verify()


def verify_archive(path: Path) -> None:
    with zipfile.ZipFile(path) as archive:
        paths = _archive_paths(archive)
        errors = _validate_structure(paths)
        errors.extend(_validate_contents(archive, paths))
        if not errors:
            errors.extend(_validate_manifest(archive))
    if errors:
        raise SystemExit("\n".join(errors))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    verify_archive(args.archive)
    print("submission archive structure and corpus integrity verified")
