"""Persistent fcntl-locked JSON session ledger with interval clipping & deduplication."""

from __future__ import annotations

import fcntl
import json
import os
import tempfile
from pathlib import Path

from ..constants import xdg_data_dir
from ..models import LockInterval, SessionRecord


def default_ledger_path() -> Path:
    return xdg_data_dir() / "sessions.json"


def _clip_and_merge_locks(
    existing: tuple[LockInterval, ...],
    incoming: tuple[LockInterval, ...],
    sess_start: float,
    now_ts: float,
) -> tuple[LockInterval, ...]:
    """Clip locks to [sess_start, now_ts], deduplicate ~1.5s start matches, and merge."""
    combined: list[LockInterval] = []
    for lk in (*existing, *incoming):
        s = max(sess_start, lk.start_ts)
        e = None if lk.end_ts is None else min(now_ts, lk.end_ts)
        if e is not None and e <= s:
            continue
        combined.append(LockInterval(start_ts=s, end_ts=e))

    if not combined:
        return ()

    combined.sort(key=lambda item: item.start_ts)
    deduped: list[LockInterval] = [combined[0]]
    for cur in combined[1:]:
        prev = deduped[-1]
        # Same lock interval starts within ~1.5s
        if abs(cur.start_ts - prev.start_ts) <= 1.5:
            # Prefer a closed end_ts or the later end_ts
            if prev.end_ts is None and cur.end_ts is not None:
                deduped[-1] = LockInterval(min(prev.start_ts, cur.start_ts), cur.end_ts)
            elif cur.end_ts is None and prev.end_ts is not None:
                deduped[-1] = LockInterval(min(prev.start_ts, cur.start_ts), prev.end_ts)
            elif prev.end_ts is not None and cur.end_ts is not None:
                deduped[-1] = LockInterval(min(prev.start_ts, cur.start_ts), max(prev.end_ts, cur.end_ts))
            continue

        # Merge overlapping closed intervals
        prev_end = now_ts if prev.end_ts is None else prev.end_ts
        if cur.start_ts <= prev_end:
            new_end = None if (prev.end_ts is None or cur.end_ts is None) else max(prev.end_ts, cur.end_ts)
            deduped[-1] = LockInterval(prev.start_ts, new_end)
        else:
            deduped.append(cur)

    return tuple(deduped)


class SessionLedger:
    """Thread/process-safe persistent session ledger stored in sessions.json."""

    def __init__(self, path: Path | None = None, max_sessions: int = 180) -> None:
        self.path = path or default_ledger_path()
        self.max_sessions = max_sessions
        self._cached_records: list[SessionRecord] | None = None
        self._last_flush_ts: float = 0.0
        self._last_flush_sig: tuple | None = None

    def _lock_file_path(self) -> Path:
        return self.path.with_suffix(".lock")

    def load(self) -> list[SessionRecord]:
        if not self.path.exists():
            return []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        if not isinstance(raw, list):
            return []
        records: list[SessionRecord] = []
        for item in raw:
            if not isinstance(item, dict):
                continue
            try:
                locks = tuple(
                    LockInterval(
                        start_ts=float(lk["start_ts"]),
                        end_ts=None if lk.get("end_ts") is None else float(lk["end_ts"]),
                    )
                    for lk in (item.get("locks") or [])
                )
                records.append(
                    SessionRecord(
                        host=str(item["host"]),
                        session_id=str(item["session_id"]),
                        username=str(item.get("username", "")),
                        uid=int(item.get("uid", 0)),
                        start_ts=float(item["start_ts"]),
                        last_seen_ts=float(item["last_seen_ts"]),
                        is_live=False,
                        is_locked=False,
                        locks=locks,
                    )
                )
            except (KeyError, TypeError, ValueError):
                continue
        return records

    def save(self, records: list[SessionRecord]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        trimmed = sorted(records, key=lambda r: r.start_ts, reverse=True)[: self.max_sessions]
        serialized = [
            {
                "host": r.host,
                "session_id": r.session_id,
                "username": r.username,
                "uid": r.uid,
                "start_ts": r.start_ts,
                "last_seen_ts": r.last_seen_ts,
                "locks": [{"start_ts": lk.start_ts, "end_ts": lk.end_ts} for lk in r.locks],
            }
            for r in trimmed
        ]
        fd, tmp_name = tempfile.mkstemp(
            prefix=".sessions-", suffix=".json", dir=str(self.path.parent)
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(serialized, fh, indent=2)
                fh.write("\n")
            os.replace(tmp_name, self.path)
        except Exception:
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
            raise

    def _update_in_memory(
        self,
        records: list[SessionRecord],
        *,
        host: str,
        session_id: str,
        username: str,
        uid: int,
        start_ts: float,
        now_ts: float,
        is_locked: bool,
        incoming_locks: tuple[LockInterval, ...],
    ) -> list[SessionRecord]:
        target_idx: int | None = None
        for i, rec in enumerate(records):
            if (
                rec.host == host
                and rec.session_id == session_id
                and abs(rec.start_ts - start_ts) <= 5.0
            ):
                target_idx = i
                break

        existing_locks = records[target_idx].locks if target_idx is not None else ()
        merged_locks = _clip_and_merge_locks(existing_locks, incoming_locks, start_ts, now_ts)

        if not is_locked and merged_locks and merged_locks[-1].end_ts is None:
            closed_last = LockInterval(merged_locks[-1].start_ts, now_ts)
            merged_locks = (*merged_locks[:-1], closed_last)
        elif is_locked and (not merged_locks or merged_locks[-1].end_ts is not None):
            merged_locks = (*merged_locks, LockInterval(now_ts, None))

        updated = SessionRecord(
            host=host,
            session_id=session_id,
            username=username,
            uid=uid,
            start_ts=start_ts,
            last_seen_ts=max(now_ts, start_ts),
            is_live=True,
            is_locked=is_locked,
            locks=merged_locks,
        )
        if target_idx is not None:
            records[target_idx] = updated
        else:
            records.append(updated)
        return records

    def flush(self) -> None:
        if self._cached_records is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self._lock_file_path()
        with open(lock_path, "a+", encoding="utf-8") as lock_fh:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
            try:
                self.save(self._cached_records)
            finally:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)

    def upsert_live_session(
        self,
        *,
        host: str,
        session_id: str,
        username: str,
        uid: int,
        start_ts: float,
        now_ts: float,
        is_locked: bool,
        incoming_locks: tuple[LockInterval, ...],
        flush_interval_sec: float = 0.0,
    ) -> list[SessionRecord]:
        """Update or insert the active session, batching disk writes when flush_interval_sec > 0."""
        if (
            flush_interval_sec > 0.0
            and self._cached_records is not None
            and (now_ts - self._last_flush_ts) < flush_interval_sec
        ):
            updated_mem = self._update_in_memory(
                list(self._cached_records),
                host=host,
                session_id=session_id,
                username=username,
                uid=uid,
                start_ts=start_ts,
                now_ts=now_ts,
                is_locked=is_locked,
                incoming_locks=incoming_locks,
            )
            sig = (host, session_id, round(start_ts, 1), is_locked, len(incoming_locks))
            if sig == self._last_flush_sig:
                self._cached_records = updated_mem
                return updated_mem

        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self._lock_file_path()
        with open(lock_path, "a+", encoding="utf-8") as lock_fh:
            fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
            try:
                records = self.load()
                records = self._update_in_memory(
                    records,
                    host=host,
                    session_id=session_id,
                    username=username,
                    uid=uid,
                    start_ts=start_ts,
                    now_ts=now_ts,
                    is_locked=is_locked,
                    incoming_locks=incoming_locks,
                )
                self.save(records)
                self._cached_records = records
                self._last_flush_ts = now_ts
                self._last_flush_sig = (host, session_id, round(start_ts, 1), is_locked, len(incoming_locks))
                return records
            finally:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
