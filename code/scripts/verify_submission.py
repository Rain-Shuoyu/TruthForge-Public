"""Verify required contents of a final TruthForge submission archive."""

from __future__ import annotations

import argparse
import zipfile
from pathlib import PurePosixPath

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("archive")
    args = parser.parse_args()
    with zipfile.ZipFile(args.archive) as archive:
        paths = [PurePosixPath(name) for name in archive.namelist() if not name.endswith("/")]
    roots = {path.parts[0] for path in paths if path.parts}
    if "code" not in roots or "实验报告.pdf" not in roots:
        raise SystemExit("压缩包根目录必须包含 code/ 和 实验报告.pdf")
    forbidden = [path for path in paths if path.name in {".env", "id_rsa"}]
    if forbidden:
        raise SystemExit(f"压缩包包含敏感文件：{forbidden}")
    print("submission archive structure verified")
