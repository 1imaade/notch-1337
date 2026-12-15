"""Background GitHub Releases version check and atomic .pyz self-update."""

from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .. import __version__
from ..constants import GITHUB_REPO


@dataclass(frozen=True)
class UpdateInfo:
    version: str
    download_url: str


def parse_semver(ver: str) -> tuple[int, int, int]:
    clean = ver.strip().lstrip("vV").split("-")[0]
    parts = clean.split(".")
    nums = [int(p) if p.isdigit() else 0 for p in parts[:3]]
    while len(nums) < 3:
        nums.append(0)
    return nums[0], nums[1], nums[2]


def is_newer_version(candidate: str, current: str = __version__) -> bool:
    return parse_semver(candidate) > parse_semver(current)


def check_latest_release_async(on_result: Callable[[UpdateInfo | None], None]) -> None:
    """Query GitHub Releases API asynchronously and notify on GLib main loop."""

    def _worker() -> None:
        info: UpdateInfo | None = None
        url = f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest"
        try:
            req = urllib.request.Request(
                url,
                headers={
                    "Accept": "application/vnd.github+json",
                    "User-Agent": f"1337-attedno-widget/{__version__}",
                },
            )
            with urllib.request.urlopen(req, timeout=8.0) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            tag = str(data.get("tag_name", ""))
            if tag and is_newer_version(tag):
                assets = data.get("assets") or []
                pyz_url = next(
                    (
                        str(a.get("browser_download_url"))
                        for a in assets
                        if str(a.get("name", "")).endswith(".pyz") and a.get("browser_download_url")
                    ),
                    "",
                )
                if pyz_url:
                    info = UpdateInfo(version=tag.lstrip("vV"), download_url=pyz_url)
        except Exception:
            info = None

        try:
            from gi.repository import GLib

            GLib.idle_add(lambda: (on_result(info), False)[1])
        except Exception:
            on_result(info)

    threading.Thread(target=_worker, daemon=True, name="attedno-update-check").start()


def apply_pyz_update(download_url: str) -> bool:
    """Download, verify zip integrity, atomically replace current .pyz, and relaunch."""
    target = Path(sys.argv[0]).resolve() if sys.argv else None
    if not target or not target.name.endswith(".pyz") or not target.exists():
        return False

    fd, tmp_name = tempfile.mkstemp(prefix=".update-", suffix=".pyz", dir=str(target.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        req = urllib.request.Request(
            download_url,
            headers={"User-Agent": f"1337-attedno-widget/{__version__}"},
        )
        with urllib.request.urlopen(req, timeout=30.0) as resp:
            tmp_path.write_bytes(resp.read())
        if not zipfile.is_zipfile(tmp_path):
            tmp_path.unlink(missing_ok=True)
            return False
        os.chmod(tmp_path, 0o755)
        os.replace(tmp_path, target)
        os.execv(sys.executable, [sys.executable, str(target), *sys.argv[1:]])
    except Exception:
        tmp_path.unlink(missing_ok=True)
        return False
    return True
