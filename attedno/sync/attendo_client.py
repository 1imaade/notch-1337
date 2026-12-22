"""Direct HTTPS client and Next.js RSC stream parser for attendo.1337.ma/students/profile."""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from datetime import datetime
from typing import Any

from ..constants import ATTENDO_PROFILE_URL, DEFAULT_PERIOD_TARGET_HOURS
from ..models import AttendoDayEntry, AttendoPeriodSnapshot
from ..time_utils import casablanca_now


class AttendoAuthExpiredError(RuntimeError):
    """Raised when Attendo redirects to /students/login or rejects the token."""


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


_TARGET_RE = re.compile(r"Attendance target\s+(\d+(?:\.\d+)?)h\s+per counted-day period", re.IGNORECASE)
_LOGIN_RE = re.compile(r'"login"\s*:\s*"([a-zA-Z0-9._-]+)"')
_EST_RE = re.compile(r'"todayHoursEstimation"\s*:\s*(?:"(\d{1,2}:\d{2})"|null)')
_TODAY_HRS_RE = re.compile(r'"todayHours"\s*:\s*([0-9]+(?:\.[0-9]+)?)')
_STUDENT_NAME_RE = re.compile(r'"login"\s*:\s*"[a-zA-Z0-9._-]+"\s*,\s*"name"\s*:\s*"([^"]+)"')
_PROMO_YEAR_RE = re.compile(r'"promoYear"\s*:\s*(\d{4})')
_STUDENT_IMG_RE = re.compile(r'"img"\s*:\s*"(https://[^"]+)"')
_CAMPUS_OBJ_RE = re.compile(r'"campus"\s*:\s*\{[^}]*"name"\s*:\s*"([^"]+)"')
_CAMPUS_DT_RE = re.compile(r"<dt>\s*Campus\s*</dt>\s*<dd>\s*([^<]+?)\s*</dd>", re.IGNORECASE)
_LOGTIME_CLAIM_RE = re.compile(r'"logtimeToClaim"\s*:\s*(\d+(?:\.\d+)?)')
_LEVEL_RE = re.compile(r'"level"\s*:\s*(\d+(?:\.\d+)?)')
_TODAY_SESSION_RE = re.compile(r'"todaySession"\s*:\s*(\{[^{}]*\})')
_INITIAL_NOW_RE = re.compile(r'"initialNow"\s*:\s*(\d{10,16})')
_MEAL_ARRAY_RE = re.compile(r'"meals"\s*:\s*(\[\s*\{.*?\}\s*\])', re.DOTALL)


def _parse_iso_timestamp(raw: str) -> float:
    text = (raw or "").strip()
    if not text:
        return 0.0
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _decode_rsc_payload(html: str) -> str:
    """Collect and unescape Next.js self.__next_f.push(...) chunks alongside raw HTML."""
    chunks: list[str] = [html]
    push_re = re.compile(r'self\.__next_f\.push\(\[\s*\d+\s*,\s*("(?:\\.|[^"\\])*")\s*\]\)')
    for match in push_re.finditer(html):
        try:
            decoded = json.loads(match.group(1))
            if isinstance(decoded, str):
                chunks.append(decoded)
        except json.JSONDecodeError:
            continue
    return "\n".join(chunks)


def _extract_json_objects_containing(text: str, marker: str) -> list[dict[str, Any]]:
    """Find balanced JSON objects containing `marker` within a stream."""
    objs: list[dict[str, Any]] = []
    idx = 0
    while True:
        pos = text.find(marker, idx)
        if pos == -1:
            break
        start = text.rfind("{", 0, pos)
        if start == -1:
            idx = pos + len(marker)
            continue
        depth = 0
        in_str = False
        escaped = False
        end = -1
        for i in range(start, len(text)):
            ch = text[i]
            if in_str:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_str = False
            else:
                if ch == '"':
                    in_str = True
                elif ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth == 0:
                        end = i + 1
                        break
        if end != -1:
            candidate = text[start:end]
            try:
                parsed = json.loads(candidate)
                if isinstance(parsed, dict):
                    objs.append(parsed)
            except json.JSONDecodeError:
                pass
            idx = end
        else:
            idx = pos + len(marker)
    return objs


def _extract_daily_entries(period_obj: dict[str, Any]) -> list[AttendoDayEntry]:
    entries: list[AttendoDayEntry] = []
    for item in period_obj.get("daily") or []:
        if not isinstance(item, dict):
            continue
        date_iso = str(item.get("date") or item.get("day") or "")[:10]
        if not date_iso:
            continue
        hrs = float(item.get("hours", item.get("total", 0.0)) or 0.0)
        counted = bool(item.get("counted", True))
        entries.append(AttendoDayEntry(date_iso=date_iso, hours=hrs, counted=counted))
    return entries


def parse_attendo_profile_html(html: str, synced_at_ts: float | None = None) -> AttendoPeriodSnapshot:
    """Extract login, current 7-day period, daily entries, and target from Attendo profile HTML."""
    now_ts = time.time() if synced_at_ts is None else synced_at_ts
    stream = _decode_rsc_payload(html)

    login_objs = [
        obj
        for obj in _extract_json_objects_containing(stream, '"login"')
        if isinstance(obj.get("login"), str)
        and (
            "campus" in obj
            or "promoYear" in obj
            or "role" in obj
            or "img" in obj
            or "email" in obj
        )
    ]
    student_obj: dict[str, Any] = login_objs[0] if login_objs else {}

    login_match = _LOGIN_RE.search(stream)
    login = str(student_obj.get("login") or (login_match.group(1) if login_match else ""))

    est_match = _EST_RE.search(stream)
    today_estimation = est_match.group(1) if (est_match and est_match.group(1)) else None

    today_hrs_match = _TODAY_HRS_RE.search(stream)
    today_hours = float(today_hrs_match.group(1)) if today_hrs_match else 0.0

    today_additional_hours = 0.0
    today_session_active = False
    today_session_host = ""
    today_observed_at_ts = 0.0
    sess_m = _TODAY_SESSION_RE.search(stream)
    if sess_m:
        try:
            sess_obj = json.loads(sess_m.group(1))
            if isinstance(sess_obj, dict):
                today_session_active = str(sess_obj.get("status", "")).lower() == "active"
                today_additional_hours = max(0.0, float(sess_obj.get("additionalHours", 0.0) or 0.0))
                today_session_host = str(sess_obj.get("host", "") or "").strip()
                today_observed_at_ts = _parse_iso_timestamp(str(sess_obj.get("observedAt", "")))
        except (ValueError, TypeError):
            pass
    if today_observed_at_ts <= 0.0:
        init_m = _INITIAL_NOW_RE.search(stream)
        if init_m:
            raw_now = float(init_m.group(1))
            today_observed_at_ts = raw_now / 1000.0 if raw_now > 1e12 else raw_now

    target_match = _TARGET_RE.search(html) or _TARGET_RE.search(stream) or _LOGTIME_CLAIM_RE.search(stream)
    campus_dict = student_obj.get("campus") if isinstance(student_obj.get("campus"), dict) else {}
    if campus_dict and campus_dict.get("logtimeToClaim") is not None and not (_TARGET_RE.search(html) or _TARGET_RE.search(stream)):
        target_hours = float(campus_dict["logtimeToClaim"])
    else:
        target_hours = float(target_match.group(1)) if target_match else DEFAULT_PERIOD_TARGET_HOURS

    name_m = _STUDENT_NAME_RE.search(stream)
    display_name = str(student_obj.get("name") or (name_m.group(1) if name_m else "")).strip()

    promo_raw = student_obj.get("promoYear")
    if promo_raw:
        cohort = f"Promo {promo_raw}"
    else:
        promo_m = _PROMO_YEAR_RE.search(stream)
        cohort = f"Promo {promo_m.group(1)}" if promo_m else ""

    img_m = _STUDENT_IMG_RE.search(stream)
    avatar_url = str(student_obj.get("img") or (img_m.group(1) if img_m else "")).strip()

    camp_m = _CAMPUS_OBJ_RE.search(stream) or _CAMPUS_DT_RE.search(html) or _CAMPUS_DT_RE.search(stream)
    raw_campus = str(campus_dict.get("name") or (camp_m.group(1) if camp_m else "")).strip()
    if raw_campus and not raw_campus.startswith("1337"):
        campus = f"1337 {raw_campus}"
    else:
        campus = raw_campus

    lvl_raw = student_obj.get("level")
    if isinstance(lvl_raw, (int, float)):
        level: float | None = round(float(lvl_raw), 2)
    else:
        lvl_m = _LEVEL_RE.search(stream)
        level = round(float(lvl_m.group(1)), 2) if lvl_m else None

    periods = _extract_json_objects_containing(stream, '"weekStart"')
    candidates = [
        obj
        for obj in periods
        if obj.get("weekStart") and obj.get("weekEnd") and isinstance(obj.get("daily"), list)
    ]
    today_iso = casablanca_now(now_ts).date().isoformat()
    chosen: dict[str, Any] | None = None
    for obj in candidates:
        ws = str(obj["weekStart"])[:10]
        we = str(obj["weekEnd"])[:10]
        if ws <= today_iso <= we:
            chosen = obj
            break
    if chosen is None and candidates:
        chosen = max(candidates, key=lambda o: str(o.get("weekEnd", ""))[:10])

    week_start = ""
    week_end = ""
    period_total = 0.0
    daily_entries: list[AttendoDayEntry] = []

    all_daily_map: dict[str, AttendoDayEntry] = {}
    for obj in sorted(candidates, key=lambda o: str(o.get("weekStart", ""))[:10]):
        for entry in _extract_daily_entries(obj):
            all_daily_map[entry.date_iso] = entry

    if chosen:
        week_start = str(chosen.get("weekStart", ""))[:10]
        week_end = str(chosen.get("weekEnd", ""))[:10]
        period_total = float(chosen.get("total", 0.0) or 0.0)
        daily_entries = _extract_daily_entries(chosen)

    all_daily_entries = tuple(all_daily_map[k] for k in sorted(all_daily_map))

    meal_badged_set: set[str] = set()
    meals_m = _MEAL_ARRAY_RE.search(stream)
    if meals_m:
        try:
            meals_list = json.loads(meals_m.group(1))
            if isinstance(meals_list, list):
                for m_item in meals_list:
                    if not isinstance(m_item, dict):
                        continue
                    d_iso = str(m_item.get("date") or "")[:10]
                    if d_iso and (m_item.get("breakfast") or m_item.get("lunch") or m_item.get("dinner")):
                        meal_badged_set.add(d_iso)
        except (ValueError, TypeError):
            pass
    meal_badged_dates = tuple(sorted(meal_badged_set))

    if not login and not week_start:
        raise ValueError("Unable to locate Attendo profile payload in HTML")

    return AttendoPeriodSnapshot(
        login=login,
        week_start=week_start,
        week_end=week_end,
        period_total_hours=period_total,
        target_hours=target_hours,
        today_hours=today_hours,
        today_estimation=today_estimation,
        daily=tuple(daily_entries),
        synced_at_ts=now_ts,
        display_name=display_name,
        campus=campus,
        cohort=cohort,
        level=level,
        avatar_url=avatar_url,
        today_additional_hours=today_additional_hours,
        today_session_active=today_session_active,
        today_session_host=today_session_host,
        today_observed_at_ts=today_observed_at_ts,
        all_daily=all_daily_entries,
        meal_badged_dates=meal_badged_dates,
    )


def fetch_attendo_profile(student_token: str, timeout: float = 12.0) -> AttendoPeriodSnapshot:
    """Fetch and parse Attendo profile directly over HTTPS using student_token."""
    if not student_token:
        raise AttendoAuthExpiredError("Missing student_token")
    opener = urllib.request.build_opener(_NoRedirectHandler())
    req = urllib.request.Request(
        ATTENDO_PROFILE_URL,
        headers={
            "Cookie": f"student_token={student_token}",
            "User-Agent": "1337-attedno-widget/1.0",
            "Accept": "text/html,application/xhtml+xml",
        },
    )
    try:
        with opener.open(req, timeout=timeout) as resp:
            if resp.status in (301, 302, 303, 307, 308):
                raise AttendoAuthExpiredError("Attendo session expired (redirected)")
            body = resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        if exc.code in (301, 302, 303, 307, 308, 401, 403):
            raise AttendoAuthExpiredError(f"Attendo auth rejected ({exc.code})") from exc
        raise
    if "/students/login" in body and "self.__next_f" not in body:
        raise AttendoAuthExpiredError("Attendo returned login screen")
    return parse_attendo_profile_html(body)
