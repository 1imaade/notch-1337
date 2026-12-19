#!/usr/bin/env python3
"""Compile Python bytecode and bundle attedno + GNOME Shell extension into dist/1337-attedno.pyz."""

from __future__ import annotations

import compileall
import os
import shutil
import subprocess
import tempfile
import zipapp
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"


def _resolve_git_commit() -> str:
    try:
        res = subprocess.run(
            ["git", "-C", str(ROOT), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        sha = (res.stdout or "").strip()
        if len(sha) == 40:
            return sha
    except (OSError, subprocess.SubprocessError):
        pass
    return ""


def build_pyz(output_path: Path | None = None, commit_sha: str | None = None) -> Path:
    DIST.mkdir(parents=True, exist_ok=True)
    target = output_path or (DIST / "1337-attedno.pyz")
    sha = (commit_sha if commit_sha is not None else _resolve_git_commit()).strip()

    with tempfile.TemporaryDirectory(prefix="attedno-build-") as tmp:
        stage = Path(tmp) / "stage"
        shutil.copytree(
            ROOT / "attedno",
            stage / "attedno",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        (stage / "attedno" / "_build_info.py").write_text(
            f'"""Build metadata generated during zipapp packaging."""\n\nBUILD_COMMIT = {sha!r}\n',
            encoding="utf-8",
        )
        ext_dir = ROOT / "extension"
        if ext_dir.is_dir():
            shutil.copytree(ext_dir, stage / "extension")
        assets_dir = ROOT / "assets"
        if assets_dir.is_dir():
            shutil.copytree(assets_dir, stage / "assets")

        compileall.compile_dir(stage / "attedno", quiet=1, legacy=True)
        for py_file in (stage / "attedno").rglob("*.py"):
            py_file.unlink()

        zipapp.create_archive(
            stage,
            target=target,
            interpreter="/usr/bin/env python3",
            main="attedno.__main__:main",
            compressed=True,
        )
    os.chmod(target, 0o755)
    return target


if __name__ == "__main__":
    out = build_pyz()
    print(f"Built standalone bundle: {out} ({out.stat().st_size} bytes)")
