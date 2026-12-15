#!/usr/bin/env python3
"""Compile Python bytecode and bundle attedno + GNOME Shell extension into dist/1337-attedno.pyz."""

from __future__ import annotations

import compileall
import os
import shutil
import tempfile
import zipapp
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"


def build_pyz(output_path: Path | None = None) -> Path:
    DIST.mkdir(parents=True, exist_ok=True)
    target = output_path or (DIST / "1337-attedno.pyz")

    with tempfile.TemporaryDirectory(prefix="attedno-build-") as tmp:
        stage = Path(tmp) / "stage"
        shutil.copytree(
            ROOT / "attedno",
            stage / "attedno",
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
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
