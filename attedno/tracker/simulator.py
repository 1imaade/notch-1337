"""Realistic simulation mode so any user can run & preview the widget away from campus."""

from __future__ import annotations

import time
from datetime import timedelta

from ..models import (
    AttendoDayEntry,
    AttendoPeriodSnapshot,
    IntraSnapshot,
    LockInterval,
    SessionRecord,
)
from ..time_utils import casablanca_now, day_bounds_ts


class CampusSimulator:
    """Provides realistic ticking local sessions, lock toggles, and Attendo/Intra snapshots."""

    def __init__(self, username: str = "demo-student", base_now: float | None = None) -> None:
        self.username = username
        self.created_at = time.time() if base_now is None else base_now
        self.is_locked = False
        self._lock_started_at: float | None = None
        self._extra_locks: list[LockInterval] = []

    def toggle_lock(self, now_ts: float | None = None) -> bool:
        now = time.time() if now_ts is None else now_ts
        if not self.is_locked:
            self.is_locked = True
            self._lock_started_at = now
        else:
            if self._lock_started_at is not None and now > self._lock_started_at:
                self._extra_locks.append(LockInterval(self._lock_started_at, now))
            self.is_locked = False
            self._lock_started_at = None
        return self.is_locked

    def get_sessions(self, now_ts: float) -> list[SessionRecord]:
        now_dt = casablanca_now(now_ts)
        today_d = now_dt.date()
        today_start, _ = day_bounds_ts(today_d)

        # Build today's active session starting ~3h20m ago (clamped at today_start)
        sess_start = max(today_start + 60, now_ts - (3 * 3600 + 22 * 60))
        break_start = sess_start + 5400
        break_end = min(now_ts - 60, break_start + 900)
        locks: list[LockInterval] = []
        if break_end > break_start:
            locks.append(LockInterval(break_start, break_end))
        locks.extend(self._extra_locks)
        if self.is_locked and self._lock_started_at is not None:
            locks.append(LockInterval(self._lock_started_at, None))

        live = SessionRecord(
            host="e2r4p8.1337.ma",
            session_id="sim-live",
            username=self.username,
            uid=1000,
            start_ts=sess_start,
            last_seen_ts=now_ts,
            is_live=True,
            is_locked=self.is_locked,
            locks=tuple(locks),
        )

        # Add 3 realistic past sessions this week for the Sessions tab & History window
        past: list[SessionRecord] = []
        for idx, hours_worked in ((1, 5.4), (2, 4.8), (3, 6.1)):
            d = today_d - timedelta(days=idx)
            d_start, _ = day_bounds_ts(d)
            s0 = d_start + 10 * 3600
            s1 = s0 + hours_worked * 3600 + 1200
            past.append(
                SessionRecord(
                    host="e2r4p8.1337.ma",
                    session_id=f"sim-{idx}",
                    username=self.username,
                    uid=1000,
                    start_ts=s0,
                    last_seen_ts=s1,
                    is_live=False,
                    is_locked=False,
                    locks=(LockInterval(s0 + 7200, s0 + 8400),),
                )
            )
        return [live, *past]

    def get_portals(self, now_ts: float) -> tuple[AttendoPeriodSnapshot, IntraSnapshot]:
        now_dt = casablanca_now(now_ts)
        today_d = now_dt.date()
        period_start = today_d - timedelta(days=today_d.weekday())
        period_end = period_start + timedelta(days=6)

        daily_entries: list[AttendoDayEntry] = []
        prior_sum = 0.0
        intra_map: dict[str, int] = {}
        sample_hours = [5.0, 5.0, 6.0, 4.0, 0.0, 0.0, 0.0]
        for i in range(7):
            d = period_start + timedelta(days=i)
            d_iso = d.isoformat()
            if d < today_d:
                h = sample_hours[i % len(sample_hours)]
                prior_sum += h
                daily_entries.append(AttendoDayEntry(date_iso=d_iso, hours=h))
                if h > 0:
                    intra_map[d_iso] = int(h * 3600 + 900)
            elif d == today_d:
                daily_entries.append(AttendoDayEntry(date_iso=d_iso, hours=3.0))
                intra_map[d_iso] = 3 * 3600 + 22 * 60
            else:
                daily_entries.append(AttendoDayEntry(date_iso=d_iso, hours=0.0))

        attendo = AttendoPeriodSnapshot(
            login=self.username,
            week_start=period_start.isoformat(),
            week_end=period_end.isoformat(),
            period_total_hours=prior_sum + 3.0,
            target_hours=30.0,
            today_hours=3.0,
            today_estimation="03:22",
            daily=tuple(daily_entries),
            synced_at_ts=now_ts,
            today_additional_hours=22 / 60.0,
            today_session_active=True,
            today_session_host="e2r4p8",
            today_observed_at_ts=now_ts,
            all_daily=tuple(daily_entries),
        )
        intra = IntraSnapshot(
            login=self.username,
            daily_seconds=intra_map,
            synced_at_ts=now_ts,
            display_name="Imad Ait Lachgar",
            level=7.42,
            cohort="Sep 2024",
            campus="1337 Benguerir",
            location="e2r4p12",
        )
        return attendo, intra
