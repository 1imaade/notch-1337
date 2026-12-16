"""Background HTTPS portal sync coordinator dispatching results via GLib.idle_add."""

from __future__ import annotations

import threading
from dataclasses import dataclass, replace
from typing import Callable

from ..models import AttendoPeriodSnapshot, BrowserChoice, IntraSnapshot
from .attendo_client import AttendoAuthExpiredError, fetch_attendo_profile
from .cookies import extract_portal_cookies
from .intra_client import (
    IntraAuthExpiredError,
    cache_intra_avatar,
    fetch_intra_profile,
    fetch_intra_stats,
)


@dataclass(frozen=True)
class SyncResult:
    attendo: AttendoPeriodSnapshot | None
    intra: IntraSnapshot | None
    source: str
    error: str | None = None


class PortalSyncService:
    """Runs Attendo & Intra HTTPS sync on a daemon thread without blocking the GTK UI."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._in_flight = False

    def is_syncing(self) -> bool:
        with self._lock:
            return self._in_flight

    def trigger_sync(
        self,
        *,
        browser_preference: BrowserChoice,
        login_hint: str,
        on_complete: Callable[[SyncResult], None],
    ) -> bool:
        with self._lock:
            if self._in_flight:
                return False
            self._in_flight = True

        def _worker() -> None:
            attendo: AttendoPeriodSnapshot | None = None
            intra: IntraSnapshot | None = None
            errors: list[str] = []
            source = ""
            try:
                pair = extract_portal_cookies(browser_preference)
                source = pair.source
                resolved_login = login_hint.strip()

                if pair.attendo_token:
                    try:
                        attendo = fetch_attendo_profile(pair.attendo_token)
                        if attendo.login and not resolved_login:
                            resolved_login = attendo.login
                    except AttendoAuthExpiredError as exc:
                        errors.append(str(exc))
                    except Exception as exc:
                        errors.append(f"Attendo: {exc}")

                if pair.intra_session:
                    profile = None
                    try:
                        profile = fetch_intra_profile(resolved_login, pair.intra_session)
                        if profile.login and not resolved_login:
                            resolved_login = profile.login
                    except IntraAuthExpiredError as exc:
                        errors.append(str(exc))
                    except Exception:
                        profile = None

                    if resolved_login:
                        try:
                            intra = fetch_intra_stats(resolved_login, pair.intra_session)
                            if profile:
                                chosen_avatar_url = profile.avatar_url or (attendo.avatar_url if attendo else "")
                                avatar_path = (
                                    cache_intra_avatar(
                                        chosen_avatar_url,
                                        resolved_login,
                                        pair.intra_session,
                                    )
                                    if chosen_avatar_url
                                    else ""
                                )
                                intra = replace(
                                    intra,
                                    display_name=profile.display_name or (attendo.display_name if attendo else ""),
                                    avatar_url=chosen_avatar_url,
                                    avatar_path=avatar_path,
                                    level=profile.level if profile.level is not None else (attendo.level if attendo else None),
                                    cohort=profile.cohort or (attendo.cohort if attendo else ""),
                                    campus=profile.campus or (attendo.campus if attendo else ""),
                                    location=profile.location,
                                )
                        except IntraAuthExpiredError as exc:
                            errors.append(str(exc))
                        except Exception as exc:
                            errors.append(f"Intra: {exc}")

                if attendo and attendo.avatar_url and (not intra or not intra.avatar_path):
                    att_avatar_path = cache_intra_avatar(
                        attendo.avatar_url,
                        resolved_login or attendo.login,
                        pair.intra_session,
                    )
                    if att_avatar_path:
                        attendo = replace(attendo, avatar_path=att_avatar_path)

                result = SyncResult(
                    attendo=attendo,
                    intra=intra,
                    source=source,
                    error="; ".join(errors) if errors else None,
                )
            finally:
                with self._lock:
                    self._in_flight = False

            try:
                from gi.repository import GLib

                GLib.idle_add(lambda: (on_complete(result), False)[1])
            except Exception:
                on_complete(result)

        threading.Thread(target=_worker, daemon=True, name="attedno-portal-sync").start()
        return True
