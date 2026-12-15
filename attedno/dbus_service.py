"""Session DBus service (ma.1337.Attendo) bridging the Python core with the GNOME Top-Bar extension."""

from __future__ import annotations

import json
import time
from typing import Callable

from gi.repository import Gio, GLib

from .i18n import is_rtl, tr
from .math_core import compute_session_net_seconds, sum_intervals
from .models import AppConfig, DashboardState
from .time_utils import casablanca_now, format_hm_compact, format_hms, format_hours_hm

DBUS_BUS_NAME = "org.attedno.Service"
DBUS_OBJECT_PATH = "/org/attedno/Service"
DBUS_INTERFACE_NAME = "org.attedno.Service"

DBUS_XML = f"""
<node>
  <interface name="{DBUS_INTERFACE_NAME}">
    <method name="GetState">
      <arg type="s" name="state_json" direction="out"/>
    </method>
    <method name="SyncNow"/>
    <method name="OpenLogin">
      <arg type="s" name="target" direction="in"/>
    </method>
    <method name="ToggleOffToday"/>
    <method name="ToggleOffDate">
      <arg type="s" name="date_iso" direction="in"/>
    </method>
    <method name="SetPanelPosition">
      <arg type="s" name="position" direction="in"/>
    </method>
    <method name="SetSimulateMode">
      <arg type="b" name="enabled" direction="in"/>
    </method>
    <method name="OpenPreferences"/>
    <method name="OpenTutorial"/>
    <method name="RegisterExtension">
      <arg type="b" name="active" direction="in"/>
    </method>
    <method name="RegisterIdleFlash">
      <arg type="b" name="ready" direction="in"/>
    </method>
    <method name="ToggleNotch"/>
    <method name="TestIdleAlert"/>
    <method name="TestIdleSound"/>
    <method name="StopIdleAlert"/>
    <method name="Quit"/>
    <signal name="StateChanged">
      <arg type="s" name="state_json"/>
    </signal>
    <signal name="ToggleNotchRequested"/>
    <signal name="IdleAlertTriggered">
      <arg type="s" name="color_hex"/>
      <arg type="d" name="opacity"/>
      <arg type="d" name="duration_sec"/>
    </signal>
    <signal name="IdleAlertStopped"/>
  </interface>
</node>
"""


def serialize_dashboard_state(state: DashboardState, config: AppConfig) -> str:
    """Serialize DashboardState + localized labels into a compact JSON string for DBus."""
    lang = config.language
    status_label = tr(
        lang,
        {
            "active": "on_track",
            "locked": "locked",
            "done": "goal_done",
            "off_day": "off_day",
            "offline": "offline",
        }.get(state.status, "on_track"),
    )
    sessions_out = []
    for sess in state.recent_sessions[:6]:
        s_dt = casablanca_now(sess.start_ts)
        net_s = compute_session_net_seconds(sess, state.now_ts)
        end_ts = state.now_ts if sess.is_live else sess.last_seen_ts
        locked_s = int(
            round(sum_intervals((lk.start_ts, lk.resolved_end(end_ts)) for lk in sess.locks))
        )
        sessions_out.append(
            {
                "date_label": s_dt.strftime("%a %d %b · %H:%M"),
                "host": sess.host,
                "host_short": sess.host.split(".")[0],
                "is_live": sess.is_live,
                "net_hms": format_hms(net_s),
                "net_compact": format_hm_compact(net_s),
                "locked_compact": format_hm_compact(locked_s),
            }
        )

    payload = {
        "username": state.username,
        "status": state.status,
        "status_label": status_label,
        "is_locked": state.is_locked,
        "is_off_day": state.is_off_day,
        "simulate_mode": config.simulate_mode,
        "panel_position": config.panel_position,
        "show_eta_in_bar": config.show_eta_in_bar,
        "language": lang,
        "rtl": is_rtl(lang),
        "today_hms": format_hms(state.today_net_sec),
        "today_hm": format_hm_compact(state.today_net_sec),
        "today_short": f"{state.today_net_sec // 3600:02d}:{(state.today_net_sec % 3600) // 60:02d}",
        "daily_target_hm": format_hm_compact(state.daily_required_sec),
        "daily_remaining_hm": format_hm_compact(state.daily_remaining_sec),
        "daily_progress": max(0.0, min(1.0, state.daily_progress)),
        "daily_pct": int(round(min(1.0, state.daily_progress) * 100)) if not state.is_off_day else 0,
        "daily_reached": state.daily_reached,
        "recorded_hours": state.attendo_recorded_today_hours,
        "eta_clock": state.eta_clock,
        "current_session_hms": format_hms(state.current_session_net_sec),
        "locked_hms": format_hms(state.today_locked_sec),
        "locked_compact": format_hm_compact(state.today_locked_sec),
        "period_range": f"{state.period_start_iso[5:]} → {state.period_end_iso[5:]}",
        "period_net_hm": format_hours_hm(state.period_net_hours),
        "period_target_h": int(round(state.period_target_hours)),
        "period_pct": int(round(min(1.0, state.period_progress) * 100)),
        "period_remaining_hm": format_hours_hm(state.period_remaining_hours),
        "next_hour_in_hm": format_hm_compact(state.next_hour_credit_sec),
        "daily_pace_hm": format_hm_compact(state.daily_pace_sec),
        "workdays_left": state.active_workdays_left,
        "profile": {
            "login": state.username,
            "display_name": state.display_name or state.username,
            "avatar_path": state.avatar_path,
            "level": state.level,
            "cohort": state.cohort,
            "campus": state.campus,
            "location": state.location,
        },
        "week_hm": format_hm_compact(state.week_net_sec),
        "month_hm": format_hm_compact(state.month_net_sec),
        "intra_linked": state.intra_linked,
        "intra_today_hm": format_hm_compact(state.intra_today_sec)
        if (state.intra_linked and state.intra_today_sec is not None)
        else tr(lang, "not_linked"),
        "attendo_linked": state.attendo_linked,
        "attendo_period_hm": (
            format_hours_hm(state.attendo_period_hours)
            if (state.attendo_linked and state.attendo_period_hours is not None and state.attendo_period_active)
            else (
                f"Last {format_hours_hm(state.attendo_period_hours)}"
                if (state.attendo_linked and state.attendo_period_hours is not None)
                else tr(lang, "not_linked")
            )
        ),
        "syncing": state.syncing,
        "update_version": state.update_version,
        "idle_alert": (
            config.idle_alert_enabled
            and state.status == "active"
            and not state.is_locked
            and state.idle_seconds >= config.idle_threshold_sec
        ),
        "days": [
            {
                "index": d.index,
                "date_iso": d.date_iso,
                "hours": round(d.hours, 2),
                "status": d.status,
            }
            for d in state.day_nodes
        ],
        "sessions": sessions_out,
        "labels": {
            "today": tr(lang, "today"),
            "sessions": tr(lang, "sessions"),
            "session": tr(lang, "current_session"),
            "locked": tr(lang, "locked"),
            "period": tr(lang, "attendo_period"),
            "remaining": tr(lang, "remaining"),
            "intra": tr(lang, "intra_name"),
            "attendo": tr(lang, "attendo_name"),
            "off_day": tr(lang, "off_day"),
            "skip_today": tr(lang, "skip_today"),
            "settings": tr(lang, "settings"),
            "week": tr(lang, "this_week"),
            "month": tr(lang, "this_month"),
            "quit": tr(lang, "quit"),
        },
    }
    return json.dumps(payload, separators=(",", ":"))


class AttendoDBusService:
    """Publishes live dashboard state and accepts commands over session DBus."""

    def __init__(
        self,
        *,
        get_state_json: Callable[[], str],
        on_sync: Callable[[], None],
        on_login: Callable[[str], None],
        on_toggle_off_today: Callable[[], None],
        on_toggle_off_date: Callable[[str], None] | None = None,
        on_set_panel_pos: Callable[[str], None],
        on_set_simulate_mode: Callable[[bool], None] | None = None,
        on_open_prefs: Callable[[], None],
        on_open_tutorial: Callable[[], None] | None = None,
        on_extension_active: Callable[[bool], None],
        on_toggle_notch: Callable[[], None] | None = None,
        on_test_idle_alert: Callable[[], None] | None = None,
        on_test_idle_sound: Callable[[], None] | None = None,
        on_stop_idle_alert: Callable[[], None] | None = None,
        on_extension_flash_ready: Callable[[bool], None] | None = None,
        on_quit: Callable[[], None],
    ) -> None:
        self._get_state_json = get_state_json
        self._on_sync = on_sync
        self._on_login = on_login
        self._on_toggle_off_today = on_toggle_off_today
        self._on_toggle_off_date = on_toggle_off_date
        self._on_set_panel_pos = on_set_panel_pos
        self._on_set_simulate_mode = on_set_simulate_mode
        self._on_open_prefs = on_open_prefs
        self._on_open_tutorial = on_open_tutorial
        self._on_extension_active = on_extension_active
        self._on_toggle_notch = on_toggle_notch
        self._on_test_idle_alert = on_test_idle_alert
        self._on_test_idle_sound = on_test_idle_sound
        self._on_stop_idle_alert = on_stop_idle_alert
        self._on_extension_flash_ready = on_extension_flash_ready
        self._on_quit = on_quit

        self._node_info = Gio.DBusNodeInfo.new_for_xml(DBUS_XML)
        self._connection: Gio.DBusConnection | None = None
        self._reg_id: int = 0
        self._owner_id: int = 0
        self._last_ext_ping: float = 0.0

    def start(self) -> None:
        self._owner_id = Gio.bus_own_name(
            Gio.BusType.SESSION,
            DBUS_BUS_NAME,
            Gio.BusNameOwnerFlags.ALLOW_REPLACEMENT | Gio.BusNameOwnerFlags.REPLACE,
            self._on_bus_acquired,
            None,
            self._on_name_lost,
        )

    def _on_name_lost(self, _conn: Gio.DBusConnection | None, _name: str) -> None:
        # Exit cleanly when a newer instance replaces us on the session bus.
        GLib.idle_add(lambda: (self._on_quit(), False)[1])

    def _on_bus_acquired(self, conn: Gio.DBusConnection, _name: str) -> None:
        self._connection = conn
        iface_info = self._node_info.lookup_interface(DBUS_INTERFACE_NAME)
        self._reg_id = conn.register_object(
            DBUS_OBJECT_PATH,
            iface_info,
            self._handle_method_call,
            None,
            None,
        )

    def _handle_method_call(
        self,
        _conn: Gio.DBusConnection,
        _sender: str,
        _obj_path: str,
        _iface_name: str,
        method_name: str,
        parameters: GLib.Variant,
        invocation: Gio.DBusMethodInvocation,
    ) -> None:
        try:
            if method_name == "GetState":
                invocation.return_value(GLib.Variant("(s)", (self._get_state_json(),)))
                return
            if method_name == "SyncNow":
                self._on_sync()
            elif method_name == "OpenLogin":
                target = parameters.unpack()[0]
                self._on_login(str(target))
            elif method_name == "ToggleOffToday":
                self._on_toggle_off_today()
            elif method_name == "ToggleOffDate":
                date_iso = str(parameters.unpack()[0])
                if self._on_toggle_off_date:
                    self._on_toggle_off_date(date_iso)
            elif method_name == "SetPanelPosition":
                pos = parameters.unpack()[0]
                self._on_set_panel_pos(str(pos))
            elif method_name == "SetSimulateMode":
                enabled = bool(parameters.unpack()[0])
                if self._on_set_simulate_mode:
                    self._on_set_simulate_mode(enabled)
            elif method_name == "OpenPreferences":
                self._on_open_prefs()
            elif method_name == "OpenTutorial":
                if self._on_open_tutorial:
                    GLib.idle_add(lambda: (self._on_open_tutorial(), False)[1])
            elif method_name == "RegisterExtension":
                active = bool(parameters.unpack()[0])
                self._last_ext_ping = time.monotonic() if active else 0.0
                self._on_extension_active(active)
            elif method_name == "RegisterIdleFlash":
                ready = bool(parameters.unpack()[0])
                if self._on_extension_flash_ready:
                    self._on_extension_flash_ready(ready)
            elif method_name == "ToggleNotch":
                if self._on_toggle_notch:
                    GLib.idle_add(lambda: (self._on_toggle_notch(), False)[1])
            elif method_name == "TestIdleAlert":
                if self._on_test_idle_alert:
                    GLib.idle_add(lambda: (self._on_test_idle_alert(), False)[1])
            elif method_name == "TestIdleSound":
                if self._on_test_idle_sound:
                    GLib.idle_add(lambda: (self._on_test_idle_sound(), False)[1])
            elif method_name == "StopIdleAlert":
                if self._on_stop_idle_alert:
                    GLib.idle_add(lambda: (self._on_stop_idle_alert(), False)[1])
            elif method_name == "Quit":
                invocation.return_value(None)
                GLib.idle_add(lambda: (self._on_quit(), False)[1])
                return
            invocation.return_value(None)
        except Exception as exc:
            invocation.return_dbus_error(f"{DBUS_INTERFACE_NAME}.Error", str(exc))

    def emit_state(self, state_json: str) -> None:
        if not self._connection:
            return
        try:
            self._connection.emit_signal(
                None,
                DBUS_OBJECT_PATH,
                DBUS_INTERFACE_NAME,
                "StateChanged",
                GLib.Variant("(s)", (state_json,)),
            )
        except Exception:
            pass

    def emit_toggle_notch(self) -> None:
        if not self._connection:
            return
        try:
            self._connection.emit_signal(
                None,
                DBUS_OBJECT_PATH,
                DBUS_INTERFACE_NAME,
                "ToggleNotchRequested",
                None,
            )
        except Exception:
            pass

    def emit_idle_alert(self, color_hex: str, opacity: float, duration_sec: float = 15.0) -> None:
        if not self._connection:
            return
        try:
            self._connection.emit_signal(
                None,
                DBUS_OBJECT_PATH,
                DBUS_INTERFACE_NAME,
                "IdleAlertTriggered",
                GLib.Variant("(sdd)", (str(color_hex), float(opacity), float(duration_sec))),
            )
        except Exception:
            pass

    def emit_idle_alert_stopped(self) -> None:
        if not self._connection:
            return
        try:
            self._connection.emit_signal(
                None,
                DBUS_OBJECT_PATH,
                DBUS_INTERFACE_NAME,
                "IdleAlertStopped",
                None,
            )
        except Exception:
            pass

    def stop(self) -> None:
        if self._connection and self._reg_id:
            try:
                self._connection.unregister_object(self._reg_id)
            except Exception:
                pass
            self._reg_id = 0
        if self._owner_id:
            try:
                Gio.bus_unown_name(self._owner_id)
            except Exception:
                pass
            self._owner_id = 0
