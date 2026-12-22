"""Immutable domain models for local sessions, portal sync, config, and dashboard state."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal


TrackingStatus = Literal["active", "locked", "done", "off_day", "offline"]
TargetMode = Literal["auto", "manual"]
LanguageCode = Literal["en", "fr", "ar"]
BrowserChoice = Literal["auto", "firefox", "zen", "chrome", "brave", "chromium", "webkit"]
AlertPosition = Literal["edges", "top", "bottom", "full"]
PanelPosition = Literal["bar_right", "right", "center"]
ShortcutBinding = Literal["<Alt>space", "<Shift>space", "<Super>space"]
DataSource = Literal["attendo", "fused"]


@dataclass(frozen=True)
class LockInterval:
    """A workstation lock span in Unix epoch seconds (end_ts=None means ongoing)."""

    start_ts: float
    end_ts: float | None = None

    def resolved_end(self, now_ts: float) -> float:
        return now_ts if self.end_ts is None else self.end_ts


@dataclass(frozen=True)
class SessionRecord:
    """One workstation session recorded from loginctl and /run/42-lock/seat0.json."""

    host: str
    session_id: str
    username: str
    uid: int
    start_ts: float
    last_seen_ts: float
    is_live: bool = False
    is_locked: bool = False
    locks: tuple[LockInterval, ...] = ()


@dataclass(frozen=True)
class AttendoDayEntry:
    """Single daily entry from Attendo's current 7-day period."""

    date_iso: str  # YYYY-MM-DD in Africa/Casablanca
    hours: float
    counted: bool = True


@dataclass(frozen=True)
class AttendoPeriodSnapshot:
    """Parsed data from https://attendo.1337.ma/students/profile."""

    login: str
    week_start: str  # YYYY-MM-DD
    week_end: str  # YYYY-MM-DD
    period_total_hours: float
    target_hours: float
    today_hours: float
    today_estimation: str | None = None  # Deprecated hidden field on Attendo; kept for compat only
    daily: tuple[AttendoDayEntry, ...] = ()
    synced_at_ts: float = 0.0
    display_name: str = ""
    campus: str = ""
    cohort: str = ""
    level: float | None = None
    avatar_url: str = ""
    avatar_path: str = ""
    today_additional_hours: float = 0.0
    today_session_active: bool = False
    today_session_host: str = ""
    today_observed_at_ts: float = 0.0
    all_daily: tuple[AttendoDayEntry, ...] = ()
    meal_badged_dates: tuple[str, ...] = ()


@dataclass(frozen=True)
class IntraSnapshot:
    """Parsed daily gross logtime and student profile metadata from 42 Intra."""

    login: str
    daily_seconds: dict[str, int] = field(default_factory=dict)  # YYYY-MM-DD -> seconds
    synced_at_ts: float = 0.0
    display_name: str = ""
    avatar_url: str = ""
    avatar_path: str = ""
    level: float | None = None
    cohort: str = ""
    campus: str = ""
    location: str = ""


@dataclass(frozen=True)
class DayNodeState:
    """Visual state of one node inside the 7-day Attendo indicator bar."""

    index: int  # 1..7
    date_iso: str
    hours: float
    status: Literal["completed", "active", "future", "off_day", "missed"]
    is_today: bool = False


@dataclass(frozen=True)
class HourlyBucket:
    """24-hour or intraday activity point for the sparkline."""

    hour: int
    active_seconds: float


@dataclass(frozen=True)
class AppConfig:
    """User configuration persisted atomically to config.json."""

    language: LanguageCode = "en"
    panel_position: PanelPosition = "center"  # "center" (Dynamic Island default) or "bar_right" (inside top bar)
    show_eta_in_bar: bool = True
    top_bar_mode: bool = True
    pill_offset_x: int | None = None
    bar_offset_x: int | None = None
    pill_pinned: bool = False
    autostart: bool = True
    target_mode: TargetMode = "auto"
    period_target_hours: float = 30.0
    manual_daily_minutes: int = 260
    period_start_weekday: int = 0  # 0=Monday .. 6=Sunday fallback when Attendo unlinked
    off_weekdays: tuple[int, ...] = ()  # No days pre-selected off by default
    skipped_dates: tuple[str, ...] = ()
    browser_preference: BrowserChoice = "auto"
    login_override: str = ""
    sync_interval_sec: int = 120
    idle_alert_enabled: bool = True
    idle_threshold_sec: int = 270
    idle_color_hex: str = "#FBD876"
    idle_opacity: float = 0.36
    idle_border_px: int = 6
    idle_position: AlertPosition = "edges"
    idle_sound_enabled: bool = False
    idle_sound_preset: str = "soft_chime"
    shortcut_binding: ShortcutBinding = "<Alt>space"
    onboarding_completed: bool = False
    simulate_mode: bool = False
    data_source: DataSource = "attendo"


@dataclass(frozen=True)
class DashboardState:
    """Complete immutable UI view-model computed every tick."""

    now_ts: float
    today_iso: str
    username: str
    status: TrackingStatus
    is_locked: bool
    is_off_day: bool
    today_gross_sec: int
    today_locked_sec: int
    today_net_sec: int
    current_session_net_sec: int
    daily_target_sec: int
    daily_required_sec: int
    daily_remaining_sec: int
    daily_minutes_left: int
    daily_progress: float  # 0.0 .. 1.0+
    daily_reached: bool
    attendo_recorded_today_hours: int
    eta_clock: str | None  # "HH:MM" or None
    period_start_iso: str
    period_end_iso: str
    period_net_hours: float
    period_target_hours: float
    period_progress: float  # 0.0 .. 1.0+
    period_remaining_hours: float
    day_nodes: tuple[DayNodeState, ...]
    sparkline_points: tuple[float, ...]
    week_net_sec: int
    month_net_sec: int
    recent_sessions: tuple[SessionRecord, ...]
    intra_linked: bool
    intra_today_sec: int | None
    intra_last_sync_ts: float | None
    attendo_linked: bool
    attendo_period_hours: float | None
    attendo_last_sync_ts: float | None
    attendo_period_active: bool = True
    next_hour_credit_sec: int = 0
    active_workdays_left: int = 0
    daily_pace_sec: int = 0
    display_name: str = ""
    avatar_path: str = ""
    level: float | None = None
    cohort: str = ""
    campus: str = ""
    location: str = ""
    syncing: bool = False
    sync_error: str | None = None
    update_version: str | None = None
    idle_seconds: float = 0.0
    attendo_recorded_today_sec: int = 0
    attendo_additional_today_sec: int = 0
    today_badged: bool | None = None
    active_work_live: bool = False
    overtime_hours: float = 0.0
