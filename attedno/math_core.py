"""Core interval math, Attendo 35-minute rounding, data fusion, and ETA pacing."""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Iterable

from .constants import ATTENDO_ROUNDING_OFFSET_SEC
from .models import (
    AppConfig,
    AttendoPeriodSnapshot,
    DashboardState,
    DayNodeState,
    IntraSnapshot,
    LockInterval,
    SessionRecord,
    TrackingStatus,
)
from .time_utils import (
    casablanca_now,
    casablanca_today_iso,
    date_range_inclusive,
    day_bounds_ts,
    format_eta_clock,
)


def merge_intervals(intervals: Iterable[tuple[float, float]]) -> list[tuple[float, float]]:
    """Sort and merge overlapping or touching [start, end] spans."""
    cleaned = [(float(s), float(e)) for s, e in intervals if e > s]
    if not cleaned:
        return []
    cleaned.sort(key=lambda item: item[0])
    merged: list[tuple[float, float]] = [cleaned[0]]
    for start, end in cleaned[1:]:
        prev_start, prev_end = merged[-1]
        if start <= prev_end:
            merged[-1] = (prev_start, max(prev_end, end))
        else:
            merged.append((start, end))
    return merged


def sum_intervals(intervals: Iterable[tuple[float, float]]) -> float:
    """Total duration in seconds of merged non-overlapping intervals."""
    return sum(max(0.0, e - s) for s, e in merge_intervals(intervals))


def clip_interval(start: float, end: float, win_start: float, win_end: float) -> tuple[float, float] | None:
    """Clip [start, end] to [win_start, win_end], returning None if empty."""
    s = max(start, win_start)
    e = min(end, win_end)
    return (s, e) if e > s else None


def compute_window_totals(
    sessions: Iterable[SessionRecord],
    win_start: float,
    win_end: float,
    now_ts: float,
) -> tuple[int, int, int]:
    """Return (gross_seconds, locked_seconds, net_seconds) for [win_start, win_end)."""
    gross_spans: list[tuple[float, float]] = []
    lock_spans: list[tuple[float, float]] = []

    for sess in sessions:
        sess_end = now_ts if sess.is_live else max(sess.start_ts, sess.last_seen_ts)
        clipped_sess = clip_interval(sess.start_ts, sess_end, win_start, win_end)
        if not clipped_sess:
            continue
        gross_spans.append(clipped_sess)
        s_lo, s_hi = clipped_sess
        for lock in sess.locks:
            lock_end = lock.resolved_end(now_ts)
            clipped_lock = clip_interval(lock.start_ts, lock_end, s_lo, s_hi)
            if clipped_lock:
                lock_spans.append(clipped_lock)

    gross = int(round(sum_intervals(gross_spans)))
    locked = int(round(sum_intervals(lock_spans)))
    net = max(0, gross - locked)
    return gross, locked, net


def compute_session_net_seconds(session: SessionRecord, now_ts: float) -> int:
    """Compute net active seconds for a single session."""
    _, _, net = compute_window_totals([session], session.start_ts, now_ts if session.is_live else session.last_seen_ts, now_ts)
    return net


def attendo_required_seconds(target_seconds: int) -> int:
    """Seconds needed to reach target_seconds under Attendo's 35-min rounding rule."""
    if target_seconds <= 0:
        return 0
    return max(0, target_seconds - ATTENDO_ROUNDING_OFFSET_SEC)


def attendo_remaining_seconds(logged_seconds: int, target_seconds: int) -> tuple[int, int, bool]:
    """Return (required_seconds, remaining_seconds, reached) with 35-min rounding."""
    required = attendo_required_seconds(target_seconds)
    remaining = max(0, required - max(0, logged_seconds))
    minutes_left = math.ceil(remaining / 60) if remaining > 0 else 0
    return required, remaining, minutes_left == 0


def attendo_recorded_hours(logged_seconds: int) -> int:
    """Expected integer hours credited by Attendo for a single day's logged seconds."""
    if logged_seconds <= 0:
        return 0
    return max(0, (int(logged_seconds) + ATTENDO_ROUNDING_OFFSET_SEC) // 3600)


def _is_attendo_period_active(
    attendo: AttendoPeriodSnapshot | None,
    today_d: date,
) -> bool:
    """Return True if Attendo snapshot represents the currently open period.

    Attendo periods close after 7 counted days rather than a fixed Sunday, so an
    in-progress period whose last recorded entry (`week_end`) was recent and has
    fewer than 7 counted days is still the active period.
    """
    if not attendo or not attendo.week_start or not attendo.week_end:
        return False
    today_iso = today_d.isoformat()
    if attendo.week_end >= today_iso:
        return True
    try:
        we_d = date.fromisoformat(attendo.week_end)
    except ValueError:
        return False
    counted_days = sum(1 for d in attendo.daily if d.counted)
    return counted_days < 7 and 0 < (today_d - we_d).days <= 14


def infer_period_bounds(
    today_d: date,
    attendo: AttendoPeriodSnapshot | None,
    period_start_weekday: int,
    config: AppConfig | None = None,
) -> tuple[str, str]:
    """Determine active period bounds (start_iso, end_iso), extending open <7-counted-day periods."""
    today_iso = today_d.isoformat()
    if _is_attendo_period_active(attendo, today_d):
        assert attendo is not None
        if attendo.week_end >= today_iso:
            return attendo.week_start, attendo.week_end
        counted_done = sum(1 for d in attendo.daily if d.counted and d.date_iso < today_iso)
        remaining_needed = max(1, 7 - counted_done)
        cur = today_d
        found = 0
        last_d = today_d
        for _ in range(21):
            off = is_day_off(cur, config) if config is not None else False
            if not off:
                found += 1
                last_d = cur
                if found >= remaining_needed:
                    break
            cur += timedelta(days=1)
        return attendo.week_start, last_d.isoformat()
    delta = (today_d.weekday() - period_start_weekday) % 7
    start_d = today_d - timedelta(days=delta)
    end_d = start_d + timedelta(days=6)
    return start_d.isoformat(), end_d.isoformat()


def is_day_off(day_d: date, config: AppConfig) -> bool:
    """Check whether a Casablanca date is marked as a weekly off-day or explicit skip."""
    return (day_d.weekday() in config.off_weekdays) or (day_d.isoformat() in config.skipped_dates)


def compute_hourly_sparkline(
    sessions: Iterable[SessionRecord],
    today_d: date,
    now_ts: float,
) -> tuple[float, ...]:
    """Build 24 hourly net active ratios (0.0..1.0) for today's sparkline."""
    day_start, _ = day_bounds_ts(today_d)
    buckets: list[float] = []
    sess_list = list(sessions)
    for hour in range(24):
        h_start = day_start + hour * 3600
        h_end = h_start + 3600
        if h_start > now_ts:
            buckets.append(0.0)
            continue
        _, _, net = compute_window_totals(sess_list, h_start, min(h_end, now_ts), now_ts)
        buckets.append(min(1.0, net / 3600.0))
    return tuple(buckets)


def build_dashboard_state(
    *,
    now_ts: float,
    username: str,
    sessions: list[SessionRecord],
    config: AppConfig,
    attendo: AttendoPeriodSnapshot | None = None,
    intra: IntraSnapshot | None = None,
    syncing: bool = False,
    sync_error: str | None = None,
    update_version: str | None = None,
    idle_seconds: float = 0.0,
) -> DashboardState:
    """Fuse local sessions, 42 Intra, and 1337 Attendo into a complete UI snapshot."""
    now_dt = casablanca_now(now_ts)
    today_d = now_dt.date()
    today_iso = today_d.isoformat()
    today_start, today_end = day_bounds_ts(today_d)

    local_gross, local_locked, local_net = compute_window_totals(
        sessions, today_start, min(today_end, now_ts), now_ts
    )

    live_session = next((s for s in reversed(sessions) if s.is_live), None)
    is_locked = bool(live_session and live_session.is_locked)
    current_session_net = compute_session_net_seconds(live_session, now_ts) if live_session else 0

    intra_today_sec: int | None = None
    if intra and today_iso in intra.daily_seconds:
        intra_today_sec = intra.daily_seconds[today_iso]

    attendo_same_day = bool(
        attendo and (attendo.synced_at_ts <= 0 or casablanca_today_iso(attendo.synced_at_ts) == today_iso)
    )
    attendo_today_recorded_sec = int(round((attendo.today_hours if (attendo and attendo_same_day) else 0.0) * 3600))
    attendo_period_active = _is_attendo_period_active(attendo, today_d)
    use_attendo_only = config.data_source == "attendo" and attendo is not None and attendo_period_active

    if use_attendo_only:
        assert attendo is not None
        if attendo.today_estimation and attendo_same_day:
            from .time_utils import parse_hms_duration

            est_sec = parse_hms_duration(attendo.today_estimation)
            elapsed_since_sync = (
                max(0, int(now_ts - attendo.synced_at_ts))
                if (live_session and not is_locked)
                else 0
            )
            fused_gross = est_sec + min(elapsed_since_sync, 1800)
            fused_net = max(attendo_today_recorded_sec, max(0, fused_gross - local_locked))
        elif attendo_same_day:
            fused_net = attendo_today_recorded_sec
            fused_gross = fused_net + local_locked
        else:
            fused_gross = local_gross
            fused_net = local_net
    else:
        # Fused Today Gross & Net (Section 3.3 of ARCHITECTURE.md)
        # Pause live interpolation whenever the seat is locked (locked time never counts).
        fused_gross = local_gross
        if intra_today_sec is not None:
            elapsed_since_sync = (
                max(0, int(now_ts - intra.synced_at_ts))
                if (live_session and not is_locked)
                else 0
            )
            intra_live_est = intra_today_sec + min(elapsed_since_sync, 300)
            fused_gross = max(local_gross, intra_live_est)
        elif attendo and attendo.today_estimation and attendo_same_day:
            from .time_utils import parse_hms_duration

            est_sec = parse_hms_duration(attendo.today_estimation)
            fused_gross = max(local_gross, est_sec)

        fused_net = max(0, fused_gross - local_locked)
        if intra_today_sec is None:
            fused_net = max(fused_net, attendo_today_recorded_sec)

    # Period Bounds & Prior Days Fusion
    period_start_iso, period_end_iso = infer_period_bounds(
        today_d, attendo, config.period_start_weekday, config
    )
    period_dates = date_range_inclusive(period_start_iso, period_end_iso)

    attendo_daily_map: dict[str, float] = {}
    if attendo and attendo_period_active:
        for entry in attendo.daily:
            attendo_daily_map[entry.date_iso] = entry.hours

    attendo_today_recorded = attendo.today_hours if (attendo and attendo_period_active and attendo_same_day) else 0.0
    if not attendo_period_active:
        fused_net = max(0, fused_gross - local_locked)

    prior_hours = 0.0
    day_nodes: list[DayNodeState] = []
    for idx, d in enumerate(period_dates, start=1):
        d_iso = d.isoformat()
        off = is_day_off(d, config)
        if d < today_d:
            if use_attendo_only:
                hrs = attendo_daily_map.get(d_iso, 0.0)
            elif d_iso in attendo_daily_map:
                hrs = attendo_daily_map[d_iso]
            else:
                d_s, d_e = day_bounds_ts(d)
                _, _, d_net = compute_window_totals(sessions, d_s, d_e, now_ts)
                hrs = d_net / 3600.0
            prior_hours += hrs
            node_status = "off_day" if (off and hrs == 0) else ("completed" if hrs > 0 else "missed")
            day_nodes.append(DayNodeState(index=idx, date_iso=d_iso, hours=hrs, status=node_status))
        elif d == today_d:
            today_hrs_credit = max(fused_net / 3600.0, attendo_today_recorded)
            node_status = "off_day" if off else "active"
            day_nodes.append(
                DayNodeState(index=idx, date_iso=d_iso, hours=today_hrs_credit, status=node_status)
            )
        else:
            node_status = "off_day" if off else "future"
            day_nodes.append(DayNodeState(index=idx, date_iso=d_iso, hours=0.0, status=node_status))

    period_target_hours = (
        attendo.target_hours if (attendo and attendo.target_hours > 0) else config.period_target_hours
    )
    today_period_contribution_hours = max(fused_net / 3600.0, attendo_today_recorded)
    period_net_hours = prior_hours + today_period_contribution_hours
    period_progress = (period_net_hours / period_target_hours) if period_target_hours > 0 else 1.0
    period_remaining_hours = max(0.0, period_target_hours - period_net_hours)

    # Dynamic Daily Target & ETA Pacing (Section 3.4 of ARCHITECTURE.md)
    today_explicitly_skipped = today_iso in config.skipped_dates
    today_off_raw = is_day_off(today_d, config)
    # If today is a passive weekend off-day (not explicitly skipped) and the user is actively logged in,
    # treat today as an active working day so pacing and ETA stay useful.
    working_on_weekend = today_off_raw and (not today_explicitly_skipped) and (live_session is not None)
    today_off = False if working_on_weekend else today_off_raw

    active_days_left = sum(
        1 for d in period_dates if d >= today_d and ((d == today_d and working_on_weekend) or not is_day_off(d, config))
    )
    future_workdays = sum(1 for d in period_dates if d > today_d and not is_day_off(d, config))
    if today_off:
        daily_target_sec = 0
    elif config.target_mode == "manual":
        daily_target_sec = config.manual_daily_minutes * 60
    else:
        remaining_period_before_today = max(0.0, period_target_hours - prior_hours)
        if active_days_left <= 0:
            daily_target_sec = int(round(remaining_period_before_today * 3600))
        else:
            daily_target_sec = int(round((remaining_period_before_today / active_days_left) * 3600))

    daily_required_sec, daily_remaining_sec, daily_reached = attendo_remaining_seconds(
        fused_net, daily_target_sec
    )
    daily_minutes_left = math.ceil(daily_remaining_sec / 60) if daily_remaining_sec > 0 else 0
    if daily_required_sec > 0:
        daily_progress = fused_net / daily_required_sec
    else:
        daily_progress = 1.0 if not today_off else 0.0

    credited_today_h = attendo_recorded_hours(fused_net)
    next_hour_threshold = attendo_required_seconds((credited_today_h + 1) * 3600)
    next_hour_credit_sec = max(0, next_hour_threshold - fused_net) if not today_off else 0

    remaining_period_sec = max(0, int(round(period_remaining_hours * 3600)))
    if daily_reached and future_workdays > 0:
        daily_pace_sec = remaining_period_sec // future_workdays
    elif active_days_left > 0:
        daily_pace_sec = remaining_period_sec // active_days_left
    else:
        daily_pace_sec = remaining_period_sec

    # Status classification
    status: TrackingStatus
    if today_off:
        status = "off_day"
    elif is_locked:
        status = "locked"
    elif daily_reached and (daily_target_sec > 0 or (period_target_hours > 0 and period_net_hours >= period_target_hours)):
        status = "done"
    elif live_session is not None:
        status = "active"
    else:
        status = "offline"

    eta_clock: str | None = None
    if live_session is not None and not is_locked and not daily_reached and daily_remaining_sec > 0 and not today_off:
        eta_clock = format_eta_clock(now_ts + daily_remaining_sec)

    # Week & Month aggregates (combine prior days from Intra/Attendo with today's fused_net)
    week_start_d = today_d - timedelta(days=today_d.weekday())
    week_start_ts, _ = day_bounds_ts(week_start_d)
    _, _, local_week_net = compute_window_totals(sessions, week_start_ts, now_ts, now_ts)

    month_start_d = today_d.replace(day=1)
    month_start_ts, _ = day_bounds_ts(month_start_d)
    _, _, local_month_net = compute_window_totals(sessions, month_start_ts, now_ts, now_ts)

    def _prior_window_sec(win_start_d: date) -> int:
        total = 0
        cur = win_start_d
        while cur < today_d:
            iso = cur.isoformat()
            if intra and iso in intra.daily_seconds:
                total += max(0, int(intra.daily_seconds[iso]))
            elif iso in attendo_daily_map:
                total += max(0, int(round(attendo_daily_map[iso] * 3600)))
            else:
                d_s, d_e = day_bounds_ts(cur)
                _, _, d_net = compute_window_totals(sessions, d_s, d_e, now_ts)
                total += d_net
            cur += timedelta(days=1)
        return total

    week_net = max(local_week_net, _prior_window_sec(week_start_d) + fused_net)
    month_net = max(local_month_net, _prior_window_sec(month_start_d) + fused_net)

    sparkline = compute_hourly_sparkline(sessions, today_d, now_ts)
    sorted_sessions = tuple(sorted(sessions, key=lambda s: s.start_ts, reverse=True)[:25])
    active_location = ""
    if intra and intra.location:
        active_location = intra.location
    elif live_session is not None and live_session.host:
        active_location = live_session.host.split(".")[0]

    return DashboardState(
        now_ts=now_ts,
        today_iso=today_iso,
        username=username,
        status=status,
        is_locked=is_locked,
        is_off_day=today_off,
        today_gross_sec=fused_gross,
        today_locked_sec=local_locked,
        today_net_sec=fused_net,
        current_session_net_sec=current_session_net,
        daily_target_sec=daily_target_sec,
        daily_required_sec=daily_required_sec,
        daily_remaining_sec=daily_remaining_sec,
        daily_minutes_left=daily_minutes_left,
        daily_progress=daily_progress,
        daily_reached=daily_reached,
        attendo_recorded_today_hours=credited_today_h,
        eta_clock=eta_clock,
        period_start_iso=period_start_iso,
        period_end_iso=period_end_iso,
        period_net_hours=period_net_hours,
        period_target_hours=period_target_hours,
        period_progress=period_progress,
        period_remaining_hours=period_remaining_hours,
        day_nodes=tuple(day_nodes),
        sparkline_points=sparkline,
        week_net_sec=week_net,
        month_net_sec=month_net,
        recent_sessions=sorted_sessions,
        intra_linked=intra is not None,
        intra_today_sec=intra_today_sec,
        intra_last_sync_ts=intra.synced_at_ts if intra else None,
        attendo_linked=attendo is not None,
        attendo_period_hours=attendo.period_total_hours if attendo else None,
        attendo_last_sync_ts=attendo.synced_at_ts if attendo else None,
        attendo_period_active=attendo_period_active,
        next_hour_credit_sec=next_hour_credit_sec,
        active_workdays_left=active_days_left,
        daily_pace_sec=daily_pace_sec,
        display_name=(intra.display_name if intra and intra.display_name else "") or (attendo.display_name if attendo else ""),
        avatar_path=(intra.avatar_path if intra and intra.avatar_path else "") or (attendo.avatar_path if attendo else ""),
        level=(intra.level if intra and intra.level is not None else None) if (intra and intra.level is not None) else (attendo.level if attendo else None),
        cohort=(intra.cohort if intra and intra.cohort else "") or (attendo.cohort if attendo else ""),
        campus=(intra.campus if intra and intra.campus else "") or (attendo.campus if attendo else ""),
        location=active_location,
        syncing=syncing,
        sync_error=sync_error,
        update_version=update_version,
        idle_seconds=idle_seconds,
    )
