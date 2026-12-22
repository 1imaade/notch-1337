"""Main background daemon + DBus + AppIndicator3 Top-Bar controller."""

from __future__ import annotations

import getpass
import os
import time
from dataclasses import replace

import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gio, GLib, Gtk

from ..config import load_config, save_config
from ..dbus_service import AttendoDBusService, serialize_dashboard_state
from ..math_core import build_dashboard_state
from ..models import AppConfig, AttendoPeriodSnapshot, DashboardState, IntraSnapshot, SessionRecord
from ..platform.autostart import extract_zipapp_assets, install_global_shortcut, sync_autostart_setting
from ..platform.idle_alert import ScreenFlashController, play_notification_sound
from ..platform.idle_monitor import IdleMonitor
from ..platform.updater import UpdateInfo, check_and_apply_auto_update_async
from ..sync.service import PortalSyncService, SyncResult
from ..sync.webkit_login import open_webkit_login_window
from ..time_utils import casablanca_today_iso
from ..tracker.ledger import SessionLedger
from ..tracker.lock_reader import read_legacy_sqlite_locks, read_seat_lock_file
from ..tracker.loginctl import discover_active_session
from ..tracker.simulator import CampusSimulator
from .notch_window import NotchWindow
from .onboarding import OnboardingWindow
from .preferences import PreferencesWindow
from .top_bar_pill import TopBarPillWindow
from .tray_indicator import TrayIndicator


class AttednoApp:
    """Runs local tracking, Attendo/Intra HTTPS sync, DBus bridge, and Top-Bar indicator."""

    def __init__(self, *, force_simulate: bool = False, headless: bool = False) -> None:
        extract_zipapp_assets()
        self.config: AppConfig = load_config()
        if force_simulate:
            self.config = replace(self.config, simulate_mode=True)

        self._headless = headless
        self._ledger = SessionLedger()
        self._simulator = CampusSimulator(username=self.config.login_override or getpass.getuser())
        self._sync_service = PortalSyncService()
        self._idle_monitor = IdleMonitor()

        self._attendo: AttendoPeriodSnapshot | None = None
        self._intra: IntraSnapshot | None = None
        self._sync_error: str | None = None
        self._update_info: UpdateInfo | None = None
        self._latest_state: DashboardState | None = None
        self._latest_json: str = "{}"
        self._last_sync_attempt = 0.0
        self._last_idle_notify_ts = 0.0
        self._idle_alert_fired = False
        self._flash_ctrl = ScreenFlashController()
        self._flash_active_until: float = 0.0
        self._flash_is_test: bool = False
        self._prefs_win: PreferencesWindow | None = None
        self._onboarding_win: OnboardingWindow | None = None
        self._popover: NotchWindow | None = None
        self._ext_active: bool = False
        self._ext_flash_ready: bool = False
        self._cached_active_session = None
        self._last_session_poll_ts: float = 0.0
        self._last_seat_locked_flag: bool | None = None

        self._tray: TrayIndicator | None = None
        self._bar_pill: TopBarPillWindow | None = None
        if not self._headless:
            self._tray = TrayIndicator(
                on_open_popover=self.toggle_popover,
                on_sync_now=self.trigger_sync,
                on_open_login=self.open_login_window,
                on_toggle_off_today=self.toggle_off_today,
                on_open_prefs=self.open_preferences,
                on_quit=self.quit,
            )
            self._bar_pill = TopBarPillWindow(
                on_toggle_notch=self.toggle_popover,
                on_sync_now=self.trigger_sync,
                on_open_login=self.open_login_window,
                on_open_prefs=self.open_preferences,
                on_offset_changed=self._on_pill_offset_changed,
                on_quit=self.quit,
            )

        self._dbus = AttendoDBusService(
            get_state_json=lambda: self._latest_json,
            on_sync=self.trigger_sync,
            on_login=self.open_login_window,
            on_toggle_off_today=self.toggle_off_today,
            on_toggle_off_date=self.toggle_off_date,
            on_set_panel_pos=self.set_panel_position,
            on_set_simulate_mode=self.set_simulate_mode,
            on_open_prefs=self.open_preferences,
            on_open_tutorial=self.open_tutorial,
            on_extension_active=self._on_extension_active,
            on_toggle_notch=self.toggle_notch_global,
            on_test_idle_alert=self.test_idle_alert,
            on_test_idle_sound=self.test_idle_sound,
            on_stop_idle_alert=self.stop_idle_alert,
            on_extension_flash_ready=self._on_extension_flash_ready,
            on_quit=self.quit,
        )
        self._dbus.start()

        self._refresh_state()
        self._tick_timer = GLib.timeout_add_seconds(1, self._on_second_tick)
        GLib.idle_add(lambda: (self.trigger_sync(), False)[1])
        self._startup_update_timer = GLib.timeout_add_seconds(8, self._trigger_auto_update)
        self._periodic_update_timer = GLib.timeout_add_seconds(1800, self._trigger_auto_update_periodic)
        if not self._headless and not self.config.onboarding_completed:
            install_global_shortcut(self.config.shortcut_binding)
            GLib.timeout_add(450, lambda: (self.open_tutorial(), False)[1])

    def _on_extension_active(self, active: bool) -> None:
        self._ext_active = active
        if not active:
            self._ext_flash_ready = False
        if self._tray:
            self._tray.set_extension_active(active)
        if self._bar_pill:
            self._bar_pill.set_extension_active(active)
        if self._prefs_win:
            self._prefs_win.update_runtime_status(state=self._latest_state, ext_active=active)

    def _on_pill_offset_changed(self, pos: str, offset_x: int) -> None:
        if pos == "bar_right":
            self._on_config_changed(replace(self.config, bar_offset_x=offset_x))
        else:
            self._on_config_changed(replace(self.config, pill_offset_x=offset_x))

    def _on_extension_flash_ready(self, ready: bool) -> None:
        self._ext_flash_ready = bool(ready)

    def toggle_notch_global(self) -> None:
        if self._ext_active:
            self._dbus.emit_toggle_notch()
        else:
            self.toggle_popover()

    def _trigger_auto_update(self) -> bool:
        self._startup_update_timer = 0
        check_and_apply_auto_update_async(
            on_before_restart=self._dbus.stop,
            on_release_found=self._on_update_checked,
        )
        return False

    def _trigger_auto_update_periodic(self) -> bool:
        check_and_apply_auto_update_async(
            on_before_restart=self._dbus.stop,
            on_release_found=self._on_update_checked,
        )
        return True

    def _on_update_checked(self, info: UpdateInfo | None) -> None:
        self._update_info = info
        self._refresh_state()

    def _collect_sessions_and_user(self, now_ts: float) -> tuple[str, list[SessionRecord]]:
        if self.config.simulate_mode:
            att, intra = self._simulator.get_portals(now_ts)
            self._attendo = att
            self._intra = intra
            return self._simulator.username, self._simulator.get_sessions(now_ts)

        user = self.config.login_override or (
            self._attendo.login if self._attendo and self._attendo.login else getpass.getuser()
        )
        uid = os.getuid()
        os_user = getpass.getuser()

        seat_lock = None
        if self._cached_active_session is not None:
            seat_lock = read_seat_lock_file(
                expected_username=self._cached_active_session.username,
                expected_uid=self._cached_active_session.uid,
                expected_session_id=self._cached_active_session.session_id,
            )

        seat_flipped = (
            seat_lock is not None
            and self._last_seat_locked_flag is not None
            and seat_lock.locked != self._last_seat_locked_flag
        )
        if seat_lock is not None:
            self._last_seat_locked_flag = seat_lock.locked

        if (
            self._cached_active_session is None
            or seat_flipped
            or (now_ts - self._last_session_poll_ts) >= 5.0
        ):
            self._cached_active_session = discover_active_session(username=os_user, uid=uid)
            self._last_session_poll_ts = now_ts

        active = self._cached_active_session
        if active:
            seat_lock = read_seat_lock_file(
                expected_username=active.username,
                expected_uid=active.uid,
                expected_session_id=active.session_id,
            )
            if seat_lock is not None:
                self._last_seat_locked_flag = seat_lock.locked
                is_locked = bool(seat_lock.locked or active.locked_hint)
            else:
                is_locked = bool(active.locked_hint)
            incoming_locks = seat_lock.intervals if seat_lock else ()
            records = self._ledger.upsert_live_session(
                host=active.host,
                session_id=active.session_id,
                username=active.username,
                uid=active.uid,
                start_ts=active.start_ts,
                now_ts=now_ts,
                is_locked=is_locked,
                incoming_locks=incoming_locks,
                flush_interval_sec=15.0,
            )
            return user, records

        records = self._ledger.load()
        if not records:
            records = read_legacy_sqlite_locks(username=user)
        return user, records

    def _refresh_state(self) -> None:
        now_ts = time.time()
        username, sessions = self._collect_sessions_and_user(now_ts)
        idle_sec = self._idle_monitor.get_idle_seconds()

        state = build_dashboard_state(
            now_ts=now_ts,
            username=username,
            sessions=sessions,
            config=self.config,
            attendo=self._attendo,
            intra=self._intra,
            syncing=self._sync_service.is_syncing(),
            sync_error=self._sync_error,
            update_version=self._update_info.version if self._update_info else None,
            idle_seconds=idle_sec,
        )
        self._latest_state = state
        self._latest_json = serialize_dashboard_state(state, self.config)
        self._dbus.emit_state(self._latest_json)

        if self._tray:
            self._tray.update_state(state, self.config)
        if self._bar_pill:
            self._bar_pill.update_state(state, self.config)
        if self._popover and self._popover.get_visible():
            try:
                self._popover.update_state(state, self.config)
            except Exception:
                pass
        if self._prefs_win:
            self._prefs_win.update_runtime_status(state=state, ext_active=self._ext_active)
        if self._onboarding_win:
            self._onboarding_win.update_runtime_status(state=state)

        if self._flash_active_until > 0.0:
            if time.monotonic() >= self._flash_active_until:
                self._flash_active_until = 0.0
                self._flash_is_test = False
            elif not self._flash_is_test and (
                (not self.config.idle_alert_enabled) or state.is_locked or idle_sec < 1.5
            ):
                self.stop_idle_alert()

        reset_cutoff = min(8.0, max(2.0, self.config.idle_threshold_sec * 0.4))
        if (not self.config.idle_alert_enabled) or state.is_locked or idle_sec < reset_cutoff:
            self._idle_alert_fired = False
        elif (
            state.status == "active"
            and idle_sec >= self.config.idle_threshold_sec
            and not self._idle_alert_fired
        ):
            self._idle_alert_fired = True
            self._last_idle_notify_ts = time.monotonic()
            self.trigger_idle_alert(idle_sec=int(idle_sec))

    def test_idle_alert(self) -> None:
        if self._flash_active_until > time.monotonic() and self._flash_is_test:
            self.stop_idle_alert()
            return
        self.trigger_idle_alert(idle_sec=self.config.idle_threshold_sec, is_test=True)

    def test_idle_sound(self) -> None:
        if not self._headless:
            play_notification_sound(self.config.idle_sound_preset)

    def stop_idle_alert(self) -> None:
        self._flash_active_until = 0.0
        self._flash_is_test = False
        self._dbus.emit_idle_alert_stopped()
        self._flash_ctrl.stop()
        try:
            self._ledger.flush()
        except Exception:
            pass

    def trigger_idle_alert(
        self, *, idle_sec: int, is_test: bool = False, duration_sec: float = 15.0
    ) -> None:
        flash_opacity = max(0.68, min(0.95, float(self.config.idle_opacity)))
        self._flash_active_until = time.monotonic() + float(duration_sec)
        self._flash_is_test = is_test
        self._dbus.emit_idle_alert(self.config.idle_color_hex, flash_opacity, float(duration_sec))
        if not self._ext_flash_ready and not self._headless:
            self._flash_ctrl.flash(
                self.config.idle_color_hex, flash_opacity, duration_sec=float(duration_sec)
            )
        if self.config.idle_sound_enabled and not self._headless:
            play_notification_sound(self.config.idle_sound_preset)
        self._send_idle_notification(idle_sec)

    def _send_idle_notification(self, idle_sec: int) -> None:
        mins, secs = divmod(max(0, idle_sec), 60)
        dur_txt = f"{mins}m {secs:02d}s" if mins > 0 else f"{secs}s"
        try:
            app = Gio.Application.get_default()
            if app is None:
                bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
                bus.call_sync(
                    "org.freedesktop.Notifications",
                    "/org/freedesktop/Notifications",
                    "org.freedesktop.Notifications",
                    "Notify",
                    GLib.Variant(
                        "(susssasa{sv}i)",
                        (
                            "notch | 1337",
                            0,
                            "preferences-desktop-screensaver-symbolic",
                            "Lock Screen Reminder",
                            f"Idle for {dur_txt} — move mouse or type to avoid campus lock.",
                            [],
                            {},
                            5000,
                        ),
                    ),
                    None,
                    Gio.DBusCallFlags.NONE,
                    1000,
                    None,
                )
        except Exception:
            pass

    def _on_second_tick(self) -> bool:
        self._refresh_state()
        if (
            not self.config.simulate_mode
            and time.time() - self._last_sync_attempt >= self.config.sync_interval_sec
        ):
            self.trigger_sync()
        return True

    def trigger_sync(self) -> None:
        self._last_sync_attempt = time.time()
        if self.config.simulate_mode:
            self._refresh_state()
            return
        login_hint = self.config.login_override or (
            self._attendo.login if self._attendo and self._attendo.login else getpass.getuser()
        )
        self._sync_service.trigger_sync(
            browser_preference=self.config.browser_preference,
            login_hint=login_hint,
            on_complete=self._on_sync_done,
        )

    def _on_sync_done(self, result: SyncResult) -> None:
        if result.attendo is not None:
            if (
                self._intra is not None
                and result.attendo.login
                and self._intra.login
                and result.attendo.login != self._intra.login
            ):
                self._intra = None
            self._attendo = result.attendo
        if result.intra is not None:
            self._intra = result.intra
        self._sync_error = result.error
        self._refresh_state()

    def toggle_popover(self) -> None:
        if self._popover is None:
            self._popover = NotchWindow(
                on_refresh=self.trigger_sync,
                on_open_prefs=self.open_preferences,
                on_open_login=self.open_login_window,
                on_toggle_off_today=self.toggle_off_today,
                on_toggle_off_date=self.toggle_off_date,
                on_exit_demo=lambda: self.set_simulate_mode(False),
                on_visibility_changed=self._on_notch_visibility_changed,
                is_pointer_over_trigger=(self._bar_pill.contains_screen_point if self._bar_pill else None),
            )
        if self._popover.get_visible() and not getattr(self._popover, "_closing", False):
            self._popover.hide_smooth()
        else:
            if self._latest_state:
                self._popover.update_state(self._latest_state, self.config)
            self._popover.show_mode("expanded")

    def _on_notch_visibility_changed(self, visible: bool) -> None:
        if self._bar_pill:
            self._bar_pill.set_notch_open(visible)

    def toggle_off_today(self) -> None:
        self.toggle_off_date(casablanca_today_iso())

    def toggle_off_date(self, date_iso: str) -> None:
        cur = set(self.config.skipped_dates)
        if date_iso in cur:
            cur.remove(date_iso)
        else:
            cur.add(date_iso)
        self._on_config_changed(replace(self.config, skipped_dates=tuple(sorted(cur))))

    def set_panel_position(self, pos: str) -> None:
        target = pos if pos in ("bar_right", "right", "center") else "right"
        if target == "bar_right":
            self._on_config_changed(replace(self.config, panel_position=target, bar_offset_x=None))
        else:
            self._on_config_changed(replace(self.config, panel_position=target, pill_offset_x=None))

    def set_simulate_mode(self, enabled: bool) -> None:
        self._on_config_changed(replace(self.config, simulate_mode=bool(enabled)))
        if not enabled:
            self.trigger_sync()

    def open_preferences(self) -> None:
        if self._prefs_win is None:
            self._prefs_win = PreferencesWindow(
                config=self.config,
                state=self._latest_state,
                ext_active=self._ext_active,
                on_config_changed=self._on_config_changed,
                on_sync_now=self.trigger_sync,
                on_open_login=self.open_login_window,
                on_test_idle_alert=self.test_idle_alert,
                on_test_idle_sound=self.test_idle_sound,
                on_stop_idle_alert=self.stop_idle_alert,
                on_open_tutorial=self.open_tutorial,
                on_quit=self.quit,
            )
        else:
            self._prefs_win.update_runtime_status(state=self._latest_state, ext_active=self._ext_active)
        self._prefs_win.show_all()
        self._prefs_win.present()

    def open_tutorial(self) -> None:
        if self._onboarding_win is None:
            self._onboarding_win = OnboardingWindow(
                config=self.config,
                state=self._latest_state,
                on_config_changed=self._on_config_changed,
                on_open_login=self.open_login_window,
                on_test_idle_alert=self.test_idle_alert,
                on_test_idle_sound=self.test_idle_sound,
                on_stop_idle_alert=self.stop_idle_alert,
                on_complete=self._on_onboarding_complete,
            )
        else:
            self._onboarding_win.update_runtime_status(self._latest_state)
            self._onboarding_win.go_to_step(0, instant=True)
        self._onboarding_win.show_all()
        self._onboarding_win.present()

    def _on_onboarding_complete(self, final_cfg: AppConfig) -> None:
        self._on_config_changed(final_cfg)
        if self._prefs_win is not None:
            self._prefs_win.destroy()
            self._prefs_win = None
        GLib.timeout_add(160, lambda: (self.toggle_notch_global(), False)[1])

    def open_login_window(self, target: str = "attendo") -> None:
        open_webkit_login_window(target=target, on_cookies_saved=self.trigger_sync)

    def _on_config_changed(self, new_cfg: AppConfig) -> None:
        prev_auto = self.config.autostart
        prev_shortcut = self.config.shortcut_binding
        if new_cfg.idle_threshold_sec != self.config.idle_threshold_sec:
            self._idle_alert_fired = False
        self.config = new_cfg
        save_config(new_cfg)
        if new_cfg.shortcut_binding != prev_shortcut:
            install_global_shortcut(new_cfg.shortcut_binding)
        if new_cfg.autostart != prev_auto:
            try:
                sync_autostart_setting(new_cfg.autostart)
            except OSError:
                pass
        self._refresh_state()

    def quit(self) -> None:
        self._flash_ctrl.stop()
        try:
            self._ledger.flush()
        except Exception:
            pass
        if self._tick_timer:
            GLib.source_remove(self._tick_timer)
        if getattr(self, "_startup_update_timer", 0):
            GLib.source_remove(self._startup_update_timer)
            self._startup_update_timer = 0
        if getattr(self, "_periodic_update_timer", 0):
            GLib.source_remove(self._periodic_update_timer)
            self._periodic_update_timer = 0
        if self._bar_pill:
            self._bar_pill.destroy()
            self._bar_pill = None
        self._dbus.stop()
        self._idle_monitor.close()
        Gtk.main_quit()

    def run(self) -> int:
        Gtk.main()
        return 0
