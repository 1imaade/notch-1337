"""Unit tests for interval math, 35-min Attendo rounding, midnight splits, and pacing."""

from datetime import datetime
from zoneinfo import ZoneInfo

from attedno.config import load_config, save_config
from attedno.math_core import (
    attendo_recorded_hours,
    attendo_remaining_seconds,
    attendo_required_seconds,
    build_dashboard_state,
    compute_window_totals,
    merge_intervals,
)
from attedno.models import (
    AppConfig,
    AttendoDayEntry,
    AttendoPeriodSnapshot,
    IntraSnapshot,
    LockInterval,
    SessionRecord,
)
from attedno.time_utils import format_eta_clock, format_hms, parse_hms_duration

TZ = ZoneInfo("Africa/Casablanca")


def ts(year: int, month: int, day: int, hour: int, minute: int = 0, second: int = 0) -> float:
    return datetime(year, month, day, hour, minute, second, tzinfo=TZ).timestamp()


def test_attendo_35_minute_rounding_rule():
    # Target 4h (14400s): required = 14400 - 1500 = 12900s (3h 35m)
    assert attendo_required_seconds(4 * 3600) == 3 * 3600 + 35 * 60
    req, rem, reached = attendo_remaining_seconds(3 * 3600 + 34 * 60, 4 * 3600)
    assert req == 12900
    assert rem == 60
    assert not reached

    _, rem2, reached2 = attendo_remaining_seconds(3 * 3600 + 35 * 60, 4 * 3600)
    assert rem2 == 0
    assert reached2

    assert attendo_recorded_hours(3 * 3600 + 34 * 60 + 59) == 3
    assert attendo_recorded_hours(3 * 3600 + 35 * 60) == 4


def test_interval_merging_prevents_double_counting():
    merged = merge_intervals([(100, 200), (150, 250), (300, 350), (350, 400)])
    assert merged == [(100.0, 250.0), (300.0, 400.0)]


def test_midnight_rollover_and_locked_subtraction():
    # Session runs 22:00 on Dec 13 -> 02:00 on Dec 14, with lock 23:30..00:30
    s_start = ts(2026, 12, 13, 22, 0)
    s_end = ts(2026, 12, 14, 2, 0)
    lock = LockInterval(ts(2026, 12, 13, 23, 30), ts(2026, 12, 14, 0, 30))
    session = SessionRecord(
        host="e1r1p1",
        session_id="42",
        username="iait-lac",
        uid=1000,
        start_ts=s_start,
        last_seen_ts=s_end,
        is_live=False,
        locks=(lock,),
    )

    # Dec 13 window: 2h gross (22:00..24:00), 30m locked (23:30..24:00) -> 1h30m net
    g13, l13, n13 = compute_window_totals([session], ts(2026, 12, 13, 0, 0), ts(2026, 12, 14, 0, 0), s_end)
    assert g13 == 7200
    assert l13 == 1800
    assert n13 == 5400

    # Dec 14 window: 2h gross (00:00..02:00), 30m locked (00:00..00:30) -> 1h30m net
    g14, l14, n14 = compute_window_totals([session], ts(2026, 12, 14, 0, 0), ts(2026, 12, 15, 0, 0), s_end)
    assert g14 == 7200
    assert l14 == 1800
    assert n14 == 5400


def test_dashboard_fusion_auto_pacing_and_eta():
    # Monday Dec 14 2026, 14:00 local time. Period Mon Dec 14 .. Sun Dec 20.
    # Off days default Sat/Sun (5,6), so 5 working days left (Mon..Fri) -> 30h / 5 = 6h/day!
    now = ts(2026, 12, 14, 14, 0)
    sess = SessionRecord(
        host="e2r3p4",
        session_id="7",
        username="iait-lac",
        uid=1000,
        start_ts=ts(2026, 12, 14, 10, 0),
        last_seen_ts=now,
        is_live=True,
        is_locked=False,
        locks=(LockInterval(ts(2026, 12, 14, 12, 0), ts(2026, 12, 14, 12, 30)),),
    )
    attendo = AttendoPeriodSnapshot(
        login="iait-lac",
        week_start="2026-12-14",
        week_end="2026-12-20",
        period_total_hours=3.0,
        target_hours=30.0,
        today_hours=3.0,
        daily=(AttendoDayEntry(date_iso="2026-12-14", hours=3.0),),
        synced_at_ts=now - 60,
    )
    intra = IntraSnapshot(
        login="iait-lac",
        daily_seconds={"2026-12-14": 4 * 3600},
        synced_at_ts=now - 60,
    )
    cfg = AppConfig(target_mode="auto", period_target_hours=30.0, off_weekdays=(5, 6), data_source="fused")
    state = build_dashboard_state(
        now_ts=now,
        username="iait-lac",
        sessions=[sess],
        config=cfg,
        attendo=attendo,
        intra=intra,
    )
    # Local gross = 4h, Intra + 60s = 4h01m -> fused_gross = 4h01m (14460s)
    # Locked = 30m (1800s) -> net = 12660s (3h31m)
    assert state.today_gross_sec == 4 * 3600 + 60
    assert state.today_locked_sec == 1800
    assert state.today_net_sec == 12660
    # Daily target = 6h = 21600s -> required with 35m rule = 20100s -> remaining = 7440s (2h04m)
    assert state.daily_target_sec == 6 * 3600
    assert state.daily_required_sec == 20100
    assert state.daily_remaining_sec == 7440
    assert state.eta_clock == format_eta_clock(now + 7440)
    assert state.status == "active"
    assert len(state.day_nodes) == 7
    assert state.day_nodes[0].status == "active"
    assert state.day_nodes[5].status == "off_day"


def test_off_day_status_and_config_roundtrip(tmp_path):
    cfg_path = tmp_path / "config.json"
    cfg = AppConfig(language="fr", target_mode="manual", manual_daily_minutes=300, off_weekdays=(0,))
    save_config(cfg, cfg_path)
    loaded = load_config(cfg_path)
    assert loaded == cfg

    # Dec 14 2026 is Monday (weekday 0) -> marked off_day
    now = ts(2026, 12, 14, 11, 0)
    state = build_dashboard_state(now_ts=now, username="iait-lac", sessions=[], config=loaded)
    assert state.status == "off_day"
    assert state.is_off_day is True
    assert state.eta_clock is None


def test_time_formatting_helpers():
    assert format_hms(3661) == "01:01:01"
    assert parse_hms_duration("04:15:30") == 4 * 3600 + 15 * 60 + 30


def test_locked_session_pauses_intra_interpolation_and_tracks_next_hour():
    # Active for 3h07m net (11220s), then currently locked for 15m (until 14:22)
    now = ts(2026, 12, 15, 14, 22)
    sess = SessionRecord(
        host="e2r4p8.1337.ma",
        session_id="9",
        username="iait-lac",
        uid=1000,
        start_ts=now - (3 * 3600 + 22 * 60),
        last_seen_ts=now,
        is_live=True,
        is_locked=True,
        locks=(LockInterval(now - 900, None),),
    )
    intra = IntraSnapshot(
        login="iait-lac",
        daily_seconds={"2026-12-15": 3 * 3600 + 22 * 60},
        synced_at_ts=now - 120,
    )
    cfg = AppConfig(target_mode="auto", period_target_hours=30.0, off_weekdays=(5, 6), data_source="fused")
    state = build_dashboard_state(now_ts=now, username="iait-lac", sessions=[sess], config=cfg, intra=intra)
    assert state.status == "locked"
    assert state.is_locked is True
    assert state.eta_clock is None
    # Intra did NOT interpolate +120s while locked, and locked 15m is excluded -> 3h07m
    assert state.today_net_sec == 3 * 3600 + 7 * 60
    assert state.attendo_recorded_today_hours == 3
    # 03:35:00 needed for 4h -> 28m left from 03:07:00
    assert state.next_hour_credit_sec == 28 * 60


def test_expired_attendo_period_falls_back_to_current_week():
    now = ts(2026, 12, 15, 4, 15)
    att = AttendoPeriodSnapshot(
        login="aait-lac",
        week_start="2026-10-19",
        week_end="2026-10-28",
        period_total_hours=33.0,
        target_hours=30.0,
        today_hours=0.0,
        daily=(AttendoDayEntry(date_iso="2026-10-19", hours=33.0),),
        synced_at_ts=now - 30,
    )
    sess = SessionRecord(
        host="laptop",
        session_id="1",
        username="aait-lac",
        uid=1000,
        start_ts=now - 50 * 60,
        last_seen_ts=now,
        is_live=True,
    )
    state = build_dashboard_state(
        now_ts=now,
        username="aait-lac",
        sessions=[sess],
        config=AppConfig(),
        attendo=att,
    )
    assert state.attendo_period_active is False
    assert state.period_start_iso == "2026-12-14"
    assert state.period_end_iso == "2026-12-20"
    assert len(state.day_nodes) == 7
    assert any(d.date_iso == "2026-12-15" and d.status == "active" for d in state.day_nodes)


def test_attendo_only_source_ignores_intra_and_local():
    now = ts(2026, 12, 15, 14, 0)
    sess = SessionRecord(
        host="e2r4p8.1337.ma",
        session_id="1",
        username="aait-lac",
        uid=1000,
        start_ts=now - 5 * 3600,
        last_seen_ts=now,
        is_live=True,
        locks=(LockInterval(now - 1800, now - 900),),
    )
    attendo = AttendoPeriodSnapshot(
        login="aait-lac",
        week_start="2026-12-14",
        week_end="2026-12-20",
        period_total_hours=6.0,
        target_hours=30.0,
        today_hours=2.0,
        today_estimation="02:15",
        daily=(
            AttendoDayEntry(date_iso="2026-12-14", hours=4.0),
            AttendoDayEntry(date_iso="2026-12-15", hours=2.0),
        ),
        synced_at_ts=now - 60,
    )
    intra = IntraSnapshot(
        login="aait-lac",
        daily_seconds={"2026-12-15": 6 * 3600},
        synced_at_ts=now - 60,
    )
    state = build_dashboard_state(
        now_ts=now,
        username="aait-lac",
        sessions=[sess],
        config=AppConfig(),  # default data_source="attendo"
        attendo=attendo,
        intra=intra,
    )
    # Uses Attendo today_estimation (2h15m = 8100s) + 60s since sync - 15m locked (900s) = 2h01m (7260s),
    # ignoring Intra 6h and local 5h gross, while honoring Attendo's 2.0h (7200s) recorded floor
    assert state.today_net_sec == 2 * 3600 + 60
    assert state.day_nodes[0].hours == 4.0
    assert round(state.period_net_hours, 2) == 6.02


def test_open_attendo_period_under_7_counted_days_stays_active():
    now = ts(2026, 12, 15, 8, 15)
    att = AttendoPeriodSnapshot(
        login="aait-lac",
        week_start="2026-12-11",
        week_end="2026-12-14",
        period_total_hours=9.86,
        target_hours=30.0,
        today_hours=0.47,
        today_estimation="01:18",
        daily=(
            AttendoDayEntry(date_iso="2026-12-11", hours=3.47, counted=True),
            AttendoDayEntry(date_iso="2026-12-12", hours=1.78, counted=False),
            AttendoDayEntry(date_iso="2026-12-13", hours=4.61, counted=True),
            AttendoDayEntry(date_iso="2026-12-14", hours=0.0, counted=True),
        ),
        synced_at_ts=now - 30,
    )
    intra = IntraSnapshot(
        login="aait-lac",
        daily_seconds={"2026-12-10": 36000, "2026-12-14": 0, "2026-12-15": 1600},
        synced_at_ts=now - 30,
    )
    state = build_dashboard_state(
        now_ts=now,
        username="aait-lac",
        sessions=[],
        config=AppConfig(),
        attendo=att,
        intra=intra,
    )
    assert state.attendo_period_active is True
    assert state.period_start_iso == "2026-12-11"
    assert state.period_end_iso == "2026-12-18"
    assert state.active_workdays_left == 4
    # Today uses Attendo today_estimation ("01:18" = 4680s), and prior_hours = 9.86h
    assert state.today_net_sec == 4680
    assert round(state.period_net_hours, 2) == 11.16
    # Daily target = (30.0 - 9.86) / 4 = 5.035h -> 18126s (5h 02m)
    assert state.daily_target_sec == 18126
    assert state.month_net_sec == 36000 + round(9.86 * 3600) + 4680


def test_stale_yesterday_attendo_not_credited_after_midnight():
    yesterday_sync = ts(2026, 12, 15, 23, 55)
    now_after_midnight = ts(2026, 12, 16, 0, 5)
    att = AttendoPeriodSnapshot(
        login="aait-lac",
        week_start="2026-12-11",
        week_end="2026-12-18",
        period_total_hours=10.0,
        target_hours=30.0,
        today_hours=4.0,
        today_estimation="04:12",
        daily=(AttendoDayEntry(date_iso="2026-12-11", hours=6.0, counted=True),),
        synced_at_ts=yesterday_sync,
    )
    state = build_dashboard_state(
        now_ts=now_after_midnight,
        username="aait-lac",
        sessions=[],
        config=AppConfig(),
        attendo=att,
    )
    assert state.today_net_sec == 0


def test_working_on_passive_weekend_off_day_shows_active_pacing():
    # Dec 19, 2026 is Saturday (weekday 5 in default off_weekdays=(5, 6))
    now = ts(2026, 12, 19, 14, 0)
    sess = SessionRecord(
        host="c1r7p3.1337.ma",
        session_id="1",
        username="aait-lac",
        uid=1000,
        start_ts=now - 3600,
        last_seen_ts=now,
        is_live=True,
    )
    att = AttendoPeriodSnapshot(
        login="aait-lac",
        week_start="2026-12-14",
        week_end="2026-12-20",
        period_total_hours=20.0,
        target_hours=30.0,
        today_hours=1.0,
        today_estimation="01:00",
        daily=(AttendoDayEntry(date_iso="2026-12-14", hours=20.0, counted=True),),
        synced_at_ts=now - 30,
    )
    state = build_dashboard_state(
        now_ts=now,
        username="aait-lac",
        sessions=[sess],
        config=AppConfig(off_weekdays=(5, 6)),
        attendo=att,
    )
    assert state.status == "active"
    assert state.daily_target_sec > 0
    assert state.eta_clock is not None
