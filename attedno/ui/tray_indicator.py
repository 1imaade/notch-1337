"""AppIndicator3 GNOME Top-Bar fallback so the timer lives next to Battery & Clock immediately."""

from __future__ import annotations

import math
from pathlib import Path
from typing import Callable

import cairo
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import Gtk

from ..constants import xdg_cache_dir
from ..i18n import tr
from ..models import AppConfig, DashboardState
from ..time_utils import format_hm_compact
from .brand_kit import status_rgb


class TrayIndicator:
    """Places the live clock + progress ring directly inside GNOME's Top Bar via AppIndicator3."""

    def __init__(
        self,
        *,
        on_open_popover: Callable[[], None],
        on_sync_now: Callable[[], None],
        on_open_login: Callable[[str], None],
        on_toggle_off_today: Callable[[], None],
        on_open_prefs: Callable[[], None],
        on_quit: Callable[[], None],
    ) -> None:
        self._indicator = None
        self._icon_dir = xdg_cache_dir() / "icons"
        self._icon_dir.mkdir(parents=True, exist_ok=True)
        self._last_icon_key: tuple[int, str] | None = None
        self._passive = False

        try:
            gi.require_version("AppIndicator3", "0.1")
            from gi.repository import AppIndicator3

            self._AppIndicator3 = AppIndicator3
        except Exception:
            return

        self._menu = Gtk.Menu()
        self._item_header = Gtk.MenuItem(label="notch | 1337")
        self._item_header.set_sensitive(False)
        self._menu.append(self._item_header)

        self._item_period = Gtk.MenuItem(label="Period: -- / 30h")
        self._item_period.set_sensitive(False)
        self._menu.append(self._item_period)
        self._menu.append(Gtk.SeparatorMenuItem())

        item_dash = Gtk.MenuItem(label="Open Notch (Top Center)")
        item_dash.connect("activate", lambda *_: on_open_popover())
        self._menu.append(item_dash)

        item_sync = Gtk.MenuItem(label="Sync Now")
        item_sync.connect("activate", lambda *_: on_sync_now())
        self._menu.append(item_sync)

        item_off = Gtk.MenuItem(label="Mark Today Off")
        item_off.connect("activate", lambda *_: on_toggle_off_today())
        self._menu.append(item_off)
        self._menu.append(Gtk.SeparatorMenuItem())

        item_intra = Gtk.MenuItem(label="Sign In: 42 Intra")
        item_intra.connect("activate", lambda *_: on_open_login("intra"))
        self._menu.append(item_intra)

        item_att = Gtk.MenuItem(label="Sign In: 1337 Attendo")
        item_att.connect("activate", lambda *_: on_open_login("attendo"))
        self._menu.append(item_att)
        self._menu.append(Gtk.SeparatorMenuItem())

        item_prefs = Gtk.MenuItem(label="Preferences")
        item_prefs.connect("activate", lambda *_: on_open_prefs())
        self._menu.append(item_prefs)

        item_quit = Gtk.MenuItem(label="Quit")
        item_quit.connect("activate", lambda *_: on_quit())
        self._menu.append(item_quit)

        self._menu.show_all()

        icon_name = self._render_ring_icon(0.0, "active")
        self._indicator = AppIndicator3.Indicator.new(
            "1337-attedno-widget",
            icon_name,
            AppIndicator3.IndicatorCategory.APPLICATION_STATUS,
        )
        self._indicator.set_icon_theme_path(str(self._icon_dir))
        self._indicator.set_status(AppIndicator3.IndicatorStatus.ACTIVE)
        self._indicator.set_menu(self._menu)
        self._indicator.set_secondary_activate_target(item_dash)

    def _render_ring_icon(self, progress: float, status: str) -> str:
        pct_bucket = int(round(max(0.0, min(1.0, progress)) * 20))
        key = (pct_bucket, status)
        name = f"attedno-ring-{status}-{pct_bucket}"
        out_png: Path = self._icon_dir / f"{name}.png"
        if self._last_icon_key == key and out_png.exists():
            return name
        self._last_icon_key = key

        size = 22
        surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, size, size)
        cr = cairo.Context(surface)
        cx = cy = size / 2.0
        rad = 7.2
        r, g, b = (1.0, 1.0, 1.0) if status == "active" else status_rgb(status)

        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_width(2.2)
        cr.set_source_rgba(1, 1, 1, 0.25)
        cr.arc(cx, cy, rad, 0, 2 * math.pi)
        cr.stroke()

        p = pct_bucket / 20.0
        if p > 0.01:
            start = -math.pi / 2.0
            end = start + 2.0 * math.pi * p
            cr.set_source_rgba(r, g, b, 0.98)
            cr.arc(cx, cy, rad, start, end)
            cr.stroke()

        surface.write_to_png(str(out_png))
        return name

    def set_extension_active(self, active: bool) -> None:
        """Hide tray icon when the native GNOME Shell extension takes over the top bar."""
        self._passive = active
        if not self._indicator:
            return
        status = (
            self._AppIndicator3.IndicatorStatus.PASSIVE
            if active
            else self._AppIndicator3.IndicatorStatus.ACTIVE
        )
        self._indicator.set_status(status)

    def update_state(self, state: DashboardState, config: AppConfig) -> None:
        if not self._indicator:
            return
        short_time = f"{state.today_net_sec // 3600:02d}:{(state.today_net_sec % 3600) // 60:02d}"
        if state.status == "locked":
            label = f"{short_time} · {tr(config.language, 'locked')}"
        elif state.status == "done":
            label = f"{short_time} ✓"
        elif config.show_eta_in_bar and state.eta_clock:
            label = f"{short_time} · → {state.eta_clock}"
        else:
            label = short_time

        self._indicator.set_label(label, "00:00 · → 00:00")
        icon_name = self._render_ring_icon(state.daily_progress, state.status)
        self._indicator.set_icon_full(icon_name, "notch | 1337")

        self._item_header.set_label(
            f"{state.username} · Today {format_hm_compact(state.today_net_sec)}"
        )
        self._item_period.set_label(
            f"Period: {state.period_net_hours:.1f}h / {state.period_target_hours:.0f}h"
        )
