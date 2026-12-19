"""Background GitHub Releases + main-branch auto-update and atomic .pyz replacement."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .. import __version__
from ..constants import GITHUB_REPO, xdg_cache_dir, xdg_data_dir
from .autostart import extract_zipapp_assets, install_gnome_extension, installed_pyz_path

_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
_UPDATE_LOCK = threading.Lock()
_FAIL_COOLDOWN_SEC = 1800.0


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


def _source_clone_dir() -> Path:
    xdg_data = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg_data) if xdg_data else Path.home() / ".local" / "share"
    return base / "notch-1337-src"


def current_build_commit(src_dir: Path | None = None) -> str:
    """Return the 40-char git commit SHA embedded in the running .pyz or local git repo."""
    try:
        from .. import _build_info  # type: ignore[attr-defined]

        sha = str(getattr(_build_info, "BUILD_COMMIT", "")).strip().lower()
        if _SHA_RE.match(sha):
            return sha
    except Exception:
        pass

    candidates = [src_dir] if src_dir is not None else [_source_clone_dir(), Path(__file__).resolve().parent.parent.parent]
    for repo in candidates:
        if repo and (repo / ".git").exists():
            try:
                res = subprocess.run(
                    ["git", "-C", str(repo), "rev-parse", "HEAD"],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                sha = (res.stdout or "").strip().lower()
                if _SHA_RE.match(sha):
                    return sha
            except (OSError, subprocess.SubprocessError):
                pass
    return ""


def is_installed_pyz_runtime() -> bool:
    """Only self-update when running from an installed standalone .pyz archive."""
    if not sys.argv:
        return False
    try:
        current = Path(sys.argv[0]).resolve()
        installed = installed_pyz_path().resolve()
        return current.is_file() and current.name.endswith(".pyz") and (
            current == installed or zipfile.is_zipfile(current)
        )
    except OSError:
        return False


def _update_state_path() -> Path:
    return xdg_cache_dir() / "update_state.json"


def _is_sha_in_cooldown(sha: str, now_ts: float | None = None) -> bool:
    now = time.time() if now_ts is None else now_ts
    try:
        data = json.loads(_update_state_path().read_text(encoding="utf-8"))
        if data.get("failed_sha") == sha and (now - float(data.get("failed_at", 0.0))) < _FAIL_COOLDOWN_SEC:
            return True
    except (OSError, ValueError, TypeError):
        pass
    return False


def _record_failed_sha(sha: str, now_ts: float | None = None) -> None:
    now = time.time() if now_ts is None else now_ts
    p = _update_state_path()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"failed_sha": sha, "failed_at": now}), encoding="utf-8")
    except OSError:
        pass


def fetch_latest_release(repo: str = GITHUB_REPO, timeout: float = 8.0) -> UpdateInfo | None:
    """Fetch latest GitHub Release if newer than current __version__ and has a .pyz asset."""
    url = f"https://api.github.com/repos/{repo}/releases/latest"
    try:
        req = urllib.request.Request(
            url,
            headers={
                "Accept": "application/vnd.github+json",
                "User-Agent": f"1337-attedno-widget/{__version__}",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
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
                return UpdateInfo(version=tag.lstrip("vV"), download_url=pyz_url)
    except Exception:
        return None
    return None


def check_latest_release_async(on_result: Callable[[UpdateInfo | None], None]) -> None:
    """Query GitHub Releases API asynchronously and notify on GLib main loop."""

    def _worker() -> None:
        info = fetch_latest_release()
        try:
            from gi.repository import GLib

            GLib.idle_add(lambda: (on_result(info), False)[1])
        except Exception:
            on_result(info)

    threading.Thread(target=_worker, daemon=True, name="attedno-update-check").start()


def fetch_remote_main_sha(repo: str = GITHUB_REPO, timeout: float = 8.0) -> str:
    """Return latest 40-char commit SHA on GitHub main branch (API first, git ls-remote fallback)."""
    url = f"https://api.github.com/repos/{repo}/commits/main"
    try:
        req = urllib.request.Request(
            url,
            headers={
                "Accept": "application/vnd.github.sha",
                "User-Agent": f"1337-attedno-widget/{__version__}",
            },
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            sha = resp.read().decode("utf-8").strip().lower()
        if _SHA_RE.match(sha):
            return sha
    except Exception:
        pass

    if shutil.which("git"):
        try:
            res = subprocess.run(
                ["git", "ls-remote", f"https://github.com/{repo}.git", "refs/heads/main"],
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            first = (res.stdout or "").strip().split()
            if first and _SHA_RE.match(first[0].lower()):
                return first[0].lower()
        except (OSError, subprocess.SubprocessError):
            pass
    return ""


def _stage_pyz_from_git_clone(src_dir: Path, target_dir: Path) -> Path | None:
    if not (src_dir / ".git").is_dir() or not shutil.which("git"):
        return None
    try:
        r_fetch = subprocess.run(
            ["git", "-C", str(src_dir), "fetch", "--depth=1", "origin", "main"],
            capture_output=True,
            text=True,
            timeout=30.0,
            check=False,
        )
        if r_fetch.returncode != 0:
            return None
        r_reset = subprocess.run(
            ["git", "-C", str(src_dir), "reset", "--hard", "origin/main"],
            capture_output=True,
            text=True,
            timeout=15.0,
            check=False,
        )
        if r_reset.returncode != 0:
            return None
        r_build = subprocess.run(
            [sys.executable, str(src_dir / "scripts" / "build_pyz.py")],
            capture_output=True,
            text=True,
            timeout=30.0,
            check=False,
        )
        built = src_dir / "dist" / "1337-attedno.pyz"
        if r_build.returncode != 0 or not built.is_file() or not zipfile.is_zipfile(built):
            return None
        fd, tmp_name = tempfile.mkstemp(prefix=".update-", suffix=".pyz", dir=str(target_dir))
        os.close(fd)
        tmp_path = Path(tmp_name)
        shutil.copy2(built, tmp_path)
        return tmp_path
    except Exception:
        return None


def _safe_extract_tar(tf: tarfile.TarFile, dest: Path) -> None:
    dest_resolved = dest.resolve()
    members = []
    for m in tf.getmembers():
        if m.issym() or m.islnk():
            continue
        target = (dest / m.name).resolve()
        if dest_resolved in target.parents or target == dest_resolved:
            members.append(m)
    tf.extractall(dest, members=members)


def _stage_pyz_from_tarball(repo: str, commit_sha: str, target_dir: Path) -> Path | None:
    tar_url = f"https://codeload.github.com/{repo}/tar.gz/refs/heads/main"
    try:
        with tempfile.TemporaryDirectory(prefix="attedno-update-src-") as tmp:
            tmp_dir = Path(tmp)
            tar_file = tmp_dir / "main.tar.gz"
            req = urllib.request.Request(tar_url, headers={"User-Agent": f"1337-attedno-widget/{__version__}"})
            with urllib.request.urlopen(req, timeout=30.0) as resp:
                tar_file.write_bytes(resp.read())
            with tarfile.open(tar_file, "r:gz") as tf:
                _safe_extract_tar(tf, tmp_dir)
            roots = [p for p in tmp_dir.iterdir() if p.is_dir() and (p / "scripts" / "build_pyz.py").is_file()]
            if not roots:
                return None
            repo_dir = roots[0]
            built_out = tmp_dir / "built.pyz"
            r_build = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    (
                        "import sys; sys.path.insert(0, sys.argv[1]); "
                        "from scripts.build_pyz import build_pyz; "
                        "from pathlib import Path; "
                        "build_pyz(Path(sys.argv[2]), commit_sha=sys.argv[3])"
                    ),
                    str(repo_dir),
                    str(built_out),
                    commit_sha,
                ],
                capture_output=True,
                text=True,
                timeout=30.0,
                check=False,
            )
            if r_build.returncode != 0 or not built_out.is_file() or not zipfile.is_zipfile(built_out):
                return None
            fd, tmp_name = tempfile.mkstemp(prefix=".update-", suffix=".pyz", dir=str(target_dir))
            os.close(fd)
            tmp_path = Path(tmp_name)
            shutil.copy2(built_out, tmp_path)
            return tmp_path
    except Exception:
        return None


def _stage_pyz_download(download_url: str, target_dir: Path) -> Path | None:
    fd, tmp_name = tempfile.mkstemp(prefix=".update-", suffix=".pyz", dir=str(target_dir))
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
            return None
        return tmp_path
    except Exception:
        tmp_path.unlink(missing_ok=True)
        return None


def apply_local_pyz_file(
    staged_pyz: Path,
    target_pyz: Path,
    *,
    on_before_restart: Callable[[], None] | None = None,
) -> bool:
    """Verify staged .pyz, atomically replace target_pyz, refresh extension, and execv relaunch."""
    try:
        if not staged_pyz.is_file() or not zipfile.is_zipfile(staged_pyz):
            staged_pyz.unlink(missing_ok=True)
            return False
        os.chmod(staged_pyz, 0o755)
        os.replace(staged_pyz, target_pyz)
        try:
            with zipfile.ZipFile(target_pyz, "r") as zf:
                dest = xdg_data_dir()
                for member in zf.namelist():
                    if not (member.startswith("assets/") or member.startswith("extension/")) or member.endswith("/"):
                        continue
                    out_p = dest / member
                    out_p.parent.mkdir(parents=True, exist_ok=True)
                    out_p.write_bytes(zf.read(member))
            install_gnome_extension(enable=True)
        except Exception:
            pass
        if on_before_restart:
            on_before_restart()
        os.execv(sys.executable, [sys.executable, str(target_pyz), *sys.argv[1:]])
    except Exception:
        staged_pyz.unlink(missing_ok=True)
        return False
    return True


def apply_pyz_update(download_url: str, *, on_before_restart: Callable[[], None] | None = None) -> bool:
    """Download, verify zip integrity, atomically replace current .pyz, and relaunch."""
    target = Path(sys.argv[0]).resolve() if sys.argv else None
    if not target or not target.name.endswith(".pyz") or not target.exists():
        return False
    staged = _stage_pyz_download(download_url, target.parent)
    if staged is None:
        return False
    return apply_local_pyz_file(staged, target, on_before_restart=on_before_restart)


def check_and_apply_auto_update_async(
    *,
    on_before_restart: Callable[[], None] | None = None,
    on_release_found: Callable[[UpdateInfo | None], None] | None = None,
) -> None:
    """Check GitHub Releases + origin/main commit and seamlessly auto-update installed .pyz."""

    def _schedule_main(fn: Callable[[], None]) -> None:
        try:
            from gi.repository import GLib

            GLib.idle_add(lambda: (fn(), False)[1])
        except Exception:
            fn()

    def _worker() -> None:
        if not _UPDATE_LOCK.acquire(blocking=False):
            return
        try:
            rel = fetch_latest_release()
            if on_release_found:
                _schedule_main(lambda r=rel: on_release_found(r))

            if not is_installed_pyz_runtime():
                return

            target_pyz = Path(sys.argv[0]).resolve()
            if rel is not None:
                staged = _stage_pyz_download(rel.download_url, target_pyz.parent)
                if staged is not None:
                    _schedule_main(lambda s=staged: apply_local_pyz_file(s, target_pyz, on_before_restart=on_before_restart))
                    return

            cur_sha = current_build_commit()
            remote_sha = fetch_remote_main_sha()
            if not cur_sha or not remote_sha or cur_sha == remote_sha:
                return
            if _is_sha_in_cooldown(remote_sha):
                return

            staged = _stage_pyz_from_git_clone(_source_clone_dir(), target_pyz.parent)
            if staged is None:
                staged = _stage_pyz_from_tarball(GITHUB_REPO, remote_sha, target_pyz.parent)
            if staged is None:
                _record_failed_sha(remote_sha)
                return

            _schedule_main(lambda s=staged: apply_local_pyz_file(s, target_pyz, on_before_restart=on_before_restart))
        finally:
            _UPDATE_LOCK.release()

    threading.Thread(target=_worker, daemon=True, name="attedno-auto-update").start()
