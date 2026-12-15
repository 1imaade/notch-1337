"""Active graphical session discovery via systemd-loginctl."""

from __future__ import annotations

import getpass
import os
import re
import socket
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True)
class ActiveSessionInfo:
    host: str
    session_id: str
    username: str
    uid: int
    session_type: str
    start_ts: float
    locked_hint: bool


_LOGINCTL_TS_FORMATS = (
    "%a %Y-%m-%d %H:%M:%S %Z",
    "%a %Y-%m-%d %H:%M:%S %z",
    "%Y-%m-%d %H:%M:%S %Z",
    "%Y-%m-%d %H:%M:%S %z",
)


def parse_loginctl_timestamp(raw: str) -> float | None:
    """Parse loginctl Timestamp property into a Unix epoch float."""
    text = raw.strip()
    if not text or text == "n/a":
        return None
    # Handle numeric offsets like +01 or +0100 or UTC
    m = re.match(r"^(.*\d{2}:\d{2}:\d{2})\s+([+-]\d{2})$", text)
    if m:
        text = f"{m.group(1)} {m.group(2)}00"
    for fmt in _LOGINCTL_TS_FORMATS:
        try:
            dt = datetime.strptime(text, fmt)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.timestamp()
        except ValueError:
            continue
    # Try stripping trailing timezone abbreviation if local
    parts = text.rsplit(" ", 1)
    if len(parts) == 2:
        for base_fmt in ("%a %Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S"):
            try:
                dt = datetime.strptime(parts[0], base_fmt)
                if parts[1].upper() == "UTC":
                    dt = dt.replace(tzinfo=timezone.utc)
                else:
                    dt = dt.astimezone()
                return dt.timestamp()
            except ValueError:
                continue
    return None


def _run_cmd(args: list[str], timeout: float = 2.0) -> str:
    try:
        res = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        return res.stdout.strip() if res.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def _parse_show_session(raw: str) -> dict[str, str]:
    props: dict[str, str] = {}
    for line in raw.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            props[k.strip()] = v.strip()
    return props


def discover_active_session(
    username: str | None = None,
    uid: int | None = None,
) -> ActiveSessionInfo | None:
    """Find the current user's active graphical (X11/Wayland) session via loginctl."""
    user = username or getpass.getuser()
    target_uid = os.getuid() if uid is None else uid
    host = socket.gethostname()

    candidates: list[str] = []
    seat_active = _run_cmd(["loginctl", "show-seat", "seat0", "-p", "ActiveSession", "--value"])
    if seat_active:
        candidates.append(seat_active)

    env_sess = os.environ.get("XDG_SESSION_ID", "").strip()
    if env_sess and env_sess not in candidates:
        candidates.append(env_sess)

    listing = _run_cmd(["loginctl", "list-sessions", "--no-legend"])
    for line in listing.splitlines():
        cols = line.split()
        if len(cols) >= 3 and cols[2] == user and cols[0] not in candidates:
            candidates.append(cols[0])

    props_keys = [
        "Id", "Name", "User", "Class", "Type",
        "State", "Active", "Timestamp", "Seat", "LockedHint",
    ]
    for sess_id in candidates:
        cmd = ["loginctl", "show-session", sess_id]
        for k in props_keys:
            cmd.extend(["-p", k])
        raw = _run_cmd(cmd)
        if not raw:
            continue
        props = _parse_show_session(raw)
        if props.get("Name") != user:
            continue
        if props.get("User") and props["User"] != str(target_uid):
            continue
        if props.get("Class") != "user":
            continue
        sess_type = props.get("Type", "")
        if sess_type not in ("x11", "wayland"):
            continue
        if props.get("State") not in ("active", "online", "closing"):
            continue

        start_ts = parse_loginctl_timestamp(props.get("Timestamp", ""))
        if start_ts is None:
            continue
        locked_hint = props.get("LockedHint", "no").lower() in ("yes", "true", "1")
        return ActiveSessionInfo(
            host=host,
            session_id=props.get("Id", sess_id),
            username=user,
            uid=target_uid,
            session_type=sess_type,
            start_ts=start_ts,
            locked_hint=locked_hint,
        )
    return None
