"""Direct HTTPS client for 42 Intra locations_stats.json and student profile metadata."""

from __future__ import annotations

import html as html_lib
import json
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from urllib.parse import urlparse

from ..constants import INTRA_PROFILE_URL, INTRA_STATS_URL_TMPL, xdg_data_dir
from ..models import IntraSnapshot
from ..time_utils import parse_hms_duration


class IntraAuthExpiredError(RuntimeError):
    """Raised when 42 Intra rejects _intra_42_session_production."""


@dataclass(frozen=True)
class IntraProfileInfo:
    """Extracted 42 Intra profile details for a student."""

    login: str = ""
    display_name: str = ""
    avatar_url: str = ""
    level: float | None = None
    cohort: str = ""
    campus: str = ""
    location: str = ""


_CDN_AVATAR_RE = re.compile(
    r"https://cdn\.intra\.42\.fr/users/[A-Za-z0-9_./%-]+\.(?:jpg|jpeg|png|webp)",
    re.IGNORECASE,
)
_TAG_STRIP_RE = re.compile(r"<[^>]+>")


def _clean_text(raw: str) -> str:
    txt = _TAG_STRIP_RE.sub("", html_lib.unescape(raw or ""))
    return " ".join(txt.split()).strip()


def parse_intra_profile_html(login: str, raw_html: str) -> IntraProfileInfo:
    """Extract avatar URL, display name, level, cohort/promo, and campus from Intra HTML."""
    resolved_login = login.strip()
    if not resolved_login:
        m_login = (
            re.search(r'data-login=["\']([a-zA-Z0-9._-]+)["\']', raw_html)
            or re.search(r'"login"\s*:\s*"([a-zA-Z0-9._-]+)"', raw_html)
            or re.search(r"profile\.intra\.42\.fr/users/([a-zA-Z0-9._-]+)", raw_html)
        )
        if m_login:
            resolved_login = m_login.group(1)

    display_name = ""
    for pat in (
        r'<span[^>]*class=["\'][^"\']*\bname\b[^"\']*["\'][^>]*>(.*?)</span>',
        r'"displayname"\s*:\s*"([^"]+)"',
        r'data-displayname=["\']([^"\']+)["\']',
        r'<meta[^>]*property=["\']og:title["\'][^>]*content=["\']([^"\']+)["\']',
    ):
        m = re.search(pat, raw_html, re.IGNORECASE | re.DOTALL)
        if m:
            cand = _clean_text(m.group(1))
            if cand and "sign in" not in cand.lower():
                display_name = cand
                break

    avatar_url = ""
    avatars = _CDN_AVATAR_RE.findall(raw_html)
    if avatars:
        preferred = [u for u in avatars if "medium_" in u or "large_" in u]
        avatar_url = preferred[0] if preferred else avatars[0]

    level: float | None = None
    m_lvl = re.search(r"\blevel\s+(\d+)\s*[-–—:]\s*(\d+)%", raw_html, re.IGNORECASE)
    if m_lvl:
        level = int(m_lvl.group(1)) + min(99, int(m_lvl.group(2))) / 100.0
    else:
        m_lvl_num = re.search(r'(?:data-level|"level")\s*[:=]\s*["\']?(\d+(?:\.\d+)?)', raw_html, re.IGNORECASE)
        if m_lvl_num:
            level = float(m_lvl_num.group(1))

    cohort = ""
    m_pool_json = re.search(
        r'"pool_month"\s*:\s*"([^"]+)".*?"pool_year"\s*:\s*"([^"]+)"',
        raw_html,
        re.DOTALL,
    )
    if m_pool_json:
        cohort = f"{m_pool_json.group(1).capitalize()} {m_pool_json.group(2)}".strip()
    else:
        m_cohort = re.search(
            r"(?:Pool|Promo|Cohort|Piscine)\s*</[^>]+>\s*<[^>]+>(.*?)</[^>]+>",
            raw_html,
            re.IGNORECASE | re.DOTALL,
        )
        if m_cohort:
            cohort = _clean_text(m_cohort.group(1))

    campus = ""
    for pat in (
        r'<a[^>]*href=["\'][^"\']*/campus/\d+[^"\']*["\'][^>]*>(.*?)</a>',
        r"(?:Campus)\s*</[^>]+>\s*<[^>]+>(.*?)</[^>]+>",
        r'"campus"\s*:\s*\[\s*\{[^}]*"name"\s*:\s*"([^"]+)"',
        r'"campus"\s*:\s*"([^"]+)"',
    ):
        m_camp = re.search(pat, raw_html, re.IGNORECASE | re.DOTALL)
        if m_camp:
            cand = _clean_text(m_camp.group(1))
            if cand:
                campus = cand
                break

    location = ""
    for pat in (
        r'<div[^>]*class=["\'][^"\']*\buser-location\b[^"\']*["\'][^>]*>(.*?)</div>',
        r'<span[^>]*class=["\'][^"\']*\buser-poste-infos\b[^"\']*["\'][^>]*>(.*?)</span>',
        r'"location"\s*:\s*"([^"]+)"',
    ):
        m_loc = re.search(pat, raw_html, re.IGNORECASE | re.DOTALL)
        if m_loc:
            cand = _clean_text(m_loc.group(1))
            if cand and cand.lower() not in ("unavailable", "offline", "none", "null", "-", "n/a"):
                location = cand
                break

    return IntraProfileInfo(
        login=resolved_login,
        display_name=display_name,
        avatar_url=avatar_url,
        level=level,
        cohort=cohort,
        campus=campus,
        location=location,
    )


def _fetch_intra_html(url: str, session_cookie: str, timeout: float = 12.0) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "Cookie": f"_intra_42_session_production={session_cookie}",
            "Accept": "text/html,application/xhtml+xml",
            "User-Agent": "1337-attedno-widget/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            final_url = str(resp.geturl()).lower()
            if "signin" in final_url or "users/sign_in" in final_url:
                raise IntraAuthExpiredError("Intra session expired (redirected to sign_in)")
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise IntraAuthExpiredError(f"Intra profile rejected ({exc.code})") from exc
        raise
    if "users/sign_in" in body and "cdn.intra.42.fr/users" not in body:
        raise IntraAuthExpiredError("Intra returned login page")
    return body


def fetch_intra_profile(login: str, session_cookie: str, timeout: float = 12.0) -> IntraProfileInfo:
    """Fetch and parse student profile page directly from profile.intra.42.fr."""
    if not session_cookie:
        raise IntraAuthExpiredError("Missing _intra_42_session_production")
    target = f"{INTRA_PROFILE_URL.rstrip('/')}/users/{login}" if login else INTRA_PROFILE_URL
    body = _fetch_intra_html(target, session_cookie, timeout=timeout)
    info = parse_intra_profile_html(login, body)
    # profile.intra.42.fr redirects to profile-v3 (client-side SPA); fall back to v2 navbar pages for avatar/login.
    if not info.avatar_url:
        for fallback_url in (
            f"{INTRA_PROFILE_URL.rstrip('/')}/v3_early_access",
            "https://projects.intra.42.fr/",
        ):
            try:
                fb_body = _fetch_intra_html(fallback_url, session_cookie, timeout=timeout)
            except IntraAuthExpiredError:
                raise
            except Exception:
                continue
            fb_info = parse_intra_profile_html(info.login or login, fb_body)
            if fb_info.avatar_url or fb_info.display_name or fb_info.login:
                return IntraProfileInfo(
                    login=info.login or fb_info.login,
                    display_name=info.display_name or fb_info.display_name,
                    avatar_url=info.avatar_url or fb_info.avatar_url,
                    level=info.level if info.level is not None else fb_info.level,
                    cohort=info.cohort or fb_info.cohort,
                    campus=info.campus or fb_info.campus,
                    location=info.location or fb_info.location,
                )
    return info


def cache_intra_avatar(
    avatar_url: str,
    login: str,
    session_cookie: str = "",
    timeout: float = 10.0,
) -> str:
    """Download student avatar from cdn.intra.42.fr into XDG data cache and return local path."""
    if not avatar_url or not login:
        return ""
    parsed = urlparse(avatar_url)
    if parsed.scheme != "https" or not parsed.netloc.endswith(".42.fr"):
        return ""
    safe_login = re.sub(r"[^a-zA-Z0-9._-]", "_", login)
    out_dir = xdg_data_dir()
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"avatar_{safe_login}.jpg"

    headers = {"User-Agent": "1337-attedno-widget/1.0"}
    if session_cookie:
        headers["Cookie"] = f"_intra_42_session_production={session_cookie}"
    req = urllib.request.Request(avatar_url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read(2 * 1024 * 1024 + 1)
            if not data or len(data) > 2 * 1024 * 1024:
                return str(out_path) if out_path.exists() else ""
        tmp_path = out_path.with_suffix(".tmp")
        tmp_path.write_bytes(data)
        tmp_path.replace(out_path)
        return str(out_path)
    except (OSError, urllib.error.URLError):
        return str(out_path) if out_path.exists() else ""


def parse_intra_stats_json(
    login: str,
    raw_json: str | dict[str, str],
    synced_at_ts: float | None = None,
) -> IntraSnapshot:
    """Parse Intra locations_stats.json mapping YYYY-MM-DD -> HH:MM:SS into seconds."""
    now_ts = time.time() if synced_at_ts is None else synced_at_ts
    payload = json.loads(raw_json) if isinstance(raw_json, str) else raw_json
    if not isinstance(payload, dict):
        raise ValueError("Unexpected Intra stats payload type")
    daily_seconds: dict[str, int] = {}
    for key, val in payload.items():
        date_iso = str(key)[:10]
        if len(date_iso) == 10 and isinstance(val, str):
            daily_seconds[date_iso] = parse_hms_duration(val)
    return IntraSnapshot(login=login, daily_seconds=daily_seconds, synced_at_ts=now_ts)


def fetch_intra_stats(login: str, session_cookie: str, timeout: float = 12.0) -> IntraSnapshot:
    """Fetch daily gross logtime map directly from translate.intra.42.fr."""
    if not login or not session_cookie:
        raise IntraAuthExpiredError("Missing login or _intra_42_session_production")
    url = INTRA_STATS_URL_TMPL.format(login=login)
    req = urllib.request.Request(
        url,
        headers={
            "Cookie": f"_intra_42_session_production={session_cookie}",
            "Origin": INTRA_PROFILE_URL.rstrip("/"),
            "Referer": INTRA_PROFILE_URL,
            "Accept": "application/json",
            "User-Agent": "1337-attedno-widget/1.0",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise IntraAuthExpiredError(f"Intra session expired ({exc.code})") from exc
        raise
    return parse_intra_stats_json(login, body)
