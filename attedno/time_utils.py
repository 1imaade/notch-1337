"""Africa/Casablanca timezone helpers and duration formatting."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .constants import CASABLANCA_TZ_NAME

CASABLANCA_TZ = ZoneInfo(CASABLANCA_TZ_NAME)


def casablanca_now(now_ts: float | None = None) -> datetime:
    """Return timezone-aware datetime in Africa/Casablanca."""
    if now_ts is None:
        return datetime.now(tz=CASABLANCA_TZ)
    return datetime.fromtimestamp(now_ts, tz=CASABLANCA_TZ)


def casablanca_today_iso(now_ts: float | None = None) -> str:
    """Return YYYY-MM-DD in Africa/Casablanca."""
    return casablanca_now(now_ts).date().isoformat()


def day_bounds_ts(day: date) -> tuple[float, float]:
    """Return [start_ts, end_ts) Unix timestamps for a local Casablanca date."""
    start_dt = datetime.combine(day, time.min, tzinfo=CASABLANCA_TZ)
    end_dt = start_dt + timedelta(days=1)
    return start_dt.timestamp(), end_dt.timestamp()


def date_range_inclusive(start_iso: str, end_iso: str) -> list[date]:
    """Return list of dates from start_iso through end_iso inclusive."""
    start_d = date.fromisoformat(start_iso)
    end_d = date.fromisoformat(end_iso)
    if end_d < start_d:
        return []
    days = (end_d - start_d).days + 1
    return [start_d + timedelta(days=i) for i in range(days)]


def format_hms(seconds: int | float) -> str:
    """Format non-negative seconds as HH:MM:SS."""
    total = max(0, int(seconds))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def format_hm_compact(seconds: int | float) -> str:
    """Format seconds cleanly as 'Xh YYm' or 'Ym'."""
    total = max(0, int(seconds))
    hours, rem = divmod(total, 3600)
    minutes = rem // 60
    if hours > 0:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes}m"


def format_hours_hm(hours: float) -> str:
    """Format float hours cleanly as 'Xh YYm'."""
    return format_hm_compact(round(max(0.0, hours) * 3600))


def parse_hms_duration(raw: str) -> int:
    """Parse 'HH:MM:SS' or 'HH:MM' strings into integer seconds."""
    text = raw.strip()
    if not text:
        return 0
    parts = text.split(":")
    try:
        nums = [int(float(p)) for p in parts]
    except ValueError:
        return 0
    if len(nums) == 3:
        return max(0, nums[0] * 3600 + nums[1] * 60 + nums[2])
    if len(nums) == 2:
        return max(0, nums[0] * 3600 + nums[1] * 60)
    return 0


def format_eta_clock(eta_ts: float) -> str:
    """Format an ETA Unix timestamp as 24-hour HH:MM in Africa/Casablanca."""
    return casablanca_now(eta_ts).strftime("%H:%M")
