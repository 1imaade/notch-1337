"""Unit tests for SessionLedger, seat lock parser, loginctl parser, and CampusSimulator."""

import json
import time

from attedno.models import LockInterval
from attedno.tracker.ledger import SessionLedger
from attedno.tracker.lock_reader import read_seat_lock_file
from attedno.tracker.loginctl import parse_loginctl_timestamp
from attedno.tracker.simulator import CampusSimulator


def test_parse_loginctl_timestamp():
    ts = parse_loginctl_timestamp("Tue 2026-11-17 09:45:30 +00")
    assert ts is not None
    assert int(ts) == 1794908730
    assert parse_loginctl_timestamp("n/a") is None


def test_seat_lock_reader_validates_user_and_session(tmp_path):
    lock_file = tmp_path / "seat0.json"
    lock_file.write_text(
        json.dumps(
            {
                "username": "iait-lac",
                "uid": 1000,
                "session": "42",
                "locked": True,
                "intervals": [[1000.0, 1200.0], [1500.0, None]],
            }
        ),
        encoding="utf-8",
    )

    state = read_seat_lock_file(
        expected_username="iait-lac",
        expected_uid=1000,
        expected_session_id="42",
        lock_file=lock_file,
    )
    assert state is not None
    assert state.locked is True
    assert len(state.intervals) == 2

    # Mismatched username is rejected
    assert (
        read_seat_lock_file(
            expected_username="other",
            expected_uid=1000,
            expected_session_id="42",
            lock_file=lock_file,
        )
        is None
    )


def test_ledger_upsert_and_deduplication(tmp_path):
    ledger = SessionLedger(path=tmp_path / "sessions.json")
    t0 = 1_700_000_000.0
    ledger.upsert_live_session(
        host="e1r1p1",
        session_id="10",
        username="iait-lac",
        uid=1000,
        start_ts=t0,
        now_ts=t0 + 600,
        is_locked=False,
        incoming_locks=(LockInterval(t0 + 100.0, t0 + 200.0),),
    )
    # Near-duplicate start within 1.5s extending end_ts
    records = ledger.upsert_live_session(
        host="e1r1p1",
        session_id="10",
        username="iait-lac",
        uid=1000,
        start_ts=t0,
        now_ts=t0 + 900,
        is_locked=False,
        incoming_locks=(LockInterval(t0 + 100.8, t0 + 260.0),),
    )
    assert len(records) == 1
    assert len(records[0].locks) == 1
    assert records[0].locks[0].end_ts == t0 + 260.0


def test_simulator_produces_live_and_portal_data():
    sim = CampusSimulator(username="demo")
    now = time.time()
    sessions = sim.get_sessions(now)
    assert any(s.is_live for s in sessions)
    attendo, intra = sim.get_portals(now)
    assert attendo.login == "demo"
    assert attendo.target_hours == 30.0
    assert len(attendo.daily) == 7
    assert intra.login == "demo"
