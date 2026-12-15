"""Campus ft_lock JSON reader (/run/42-lock/seat0.json) and optional SQLite backfill."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from pathlib import Path

from ..constants import DEFAULT_LOCK_FILE, LEGACY_LOCK_SQLITE
from ..models import LockInterval, SessionRecord


@dataclass(frozen=True)
class SeatLockState:
    username: str
    uid: int
    session_id: str
    locked: bool
    intervals: tuple[LockInterval, ...]


def read_seat_lock_file(
    *,
    expected_username: str,
    expected_uid: int,
    expected_session_id: str,
    lock_file: Path | str = DEFAULT_LOCK_FILE,
) -> SeatLockState | None:
    """Parse /run/42-lock/seat0.json safely, rejecting stale or mismatched user/session data."""
    path = Path(lock_file)
    if not path.exists():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return None
    except (OSError, ValueError):
        return None

    username = str(raw.get("username", ""))
    try:
        uid = int(raw.get("uid", -1))
    except (TypeError, ValueError):
        return None
    session_id = str(raw.get("session", ""))

    if username != expected_username or uid != expected_uid:
        return None
    if expected_session_id and session_id and session_id != expected_session_id:
        return None

    locked = bool(raw.get("locked", False))
    intervals: list[LockInterval] = []
    for item in raw.get("intervals", []) or []:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        try:
            start_ts = float(item[0])
            end_ts = None if item[1] is None else float(item[1])
            if end_ts is not None and end_ts <= start_ts:
                continue
            intervals.append(LockInterval(start_ts=start_ts, end_ts=end_ts))
        except (TypeError, ValueError):
            continue

    return SeatLockState(
        username=username,
        uid=uid,
        session_id=session_id,
        locked=locked,
        intervals=tuple(intervals),
    )


def read_legacy_sqlite_locks(
    sqlite_path: Path | None = None,
    username: str = "",
    host: str = "",
) -> list[SessionRecord]:
    """Optionally backfill historical lock intervals from locks.sqlite3 read-only."""
    path = sqlite_path or LEGACY_LOCK_SQLITE
    if not path.exists():
        return []
    try:
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=1.0)
    except sqlite3.Error:
        return []

    records: list[SessionRecord] = []
    try:
        cur = conn.cursor()
        tables = {row[0] for row in cur.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if "sessions" in tables:
            rows = cur.execute(
                "SELECT session_id, start_ts, end_ts FROM sessions ORDER BY start_ts DESC LIMIT 60"
            ).fetchall()
            for sess_id, s_ts, e_ts in rows:
                locks: list[LockInterval] = []
                if "locks" in tables:
                    lrows = cur.execute(
                        "SELECT start_ts, end_ts FROM locks WHERE session_id = ?",
                        (sess_id,),
                    ).fetchall()
                    for ls, le in lrows:
                        if ls is not None:
                            locks.append(LockInterval(float(ls), None if le is None else float(le)))
                records.append(
                    SessionRecord(
                        host=host or "legacy",
                        session_id=str(sess_id),
                        username=username,
                        uid=0,
                        start_ts=float(s_ts),
                        last_seen_ts=float(e_ts or s_ts),
                        is_live=False,
                        is_locked=False,
                        locks=tuple(locks),
                    )
                )
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    return records
