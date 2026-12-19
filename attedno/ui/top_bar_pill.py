"""Floating GTK3 Top-Bar pill button when GNOME Shell extensions are unavailable or locked."""

from __future__ import annotations

import math
from typing import Callable

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from ..models import AppConfig, DashboardState
from .brand_kit import notch_ear_path, status_rgb, stroke_notch_ear_outline

PILL_CSS = """
window, .pill-root {
    background-color: transparent;
}

.top-bar-pill {
    background-color: transparent;
    background-image: none;
    border: none;
    padding: 2px 18px 4px 18px;
}

.top-bar-clock {
    color: #FFFFFF;
    font-family: "SF Mono", "JetBrains Mono", monospace;
    font-size: 11.5px;
    font-weight: 700;
    font-feature-settings: "tnum";
}

.top-bar-eta {
    color: rgba(255, 255, 255, 0.65);
    font-family: "SF Mono", "JetBrains Mono", monospace;
    font-size: 10.5px;
    font-weight: 600;
    font-feature-settings: "tnum";
}
"""


class TopBarPillWindow(Gtk.Window):
    """Compact always-on-top pill button docked inside the GNOME top bar on X11."""

    def __init__(
        self,
        *,
        on_toggle_notch: Callable[[], None],
        on_sync_now: Callable[[], None],
        on_open_login: Callable[[str], None],
        on_open_prefs: Callable[[], None],
        on_offset_changed: Callable[[int], None],
        on_quit: Callable[[], None],
    ) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        self._on_toggle_notch = on_toggle_notch
        self._on_sync_now = on_sync_now
        self._on_open_login = on_open_login
        self._on_open_prefs = on_open_prefs
        self._on_offset_changed = on_offset_changed
        self._on_quit = on_quit

        self._state: DashboardState | None = None
        self._config: AppConfig | None = None
        self._ext_active = False
        self._notch_open = False
        self._drag_active = False
        self._drag_moved = False
        self._drag_start_root_x = 0.0
        self._drag_start_win_x = 0

        self.set_title("notch | 1337 bar")
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_accept_focus(False)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.stick()
        self.set_app_paintable(True)

        screen = self.get_screen()
        if screen and screen.get_rgba_visual():
            self.set_visual(screen.get_rgba_visual())
            provider = Gtk.CssProvider()
            provider.load_from_data(PILL_CSS.encode("utf-8"))
            Gtk.StyleContext.add_provider_for_screen(
                screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
            )

        self.connect("draw", self._clear_bg)

        ev = Gtk.EventBox()
        ev.set_visible_window(False)
        ev.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.BUTTON_RELEASE_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
        )
        ev.connect("button-press-event", self._on_press)
        ev.connect("motion-notify-event", self._on_motion)
        ev.connect("button-release-event", self._on_release)

        pill = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        pill.set_app_paintable(True)
        pill.get_style_context().add_class("top-bar-pill")
        pill.set_size_request(-1, 23)
        pill.connect("draw", self._draw_pill_bg)

        self._ring = Gtk.DrawingArea()
        self._ring.set_size_request(14, 14)
        self._ring.set_valign(Gtk.Align.CENTER)
        self._ring.connect("draw", self._draw_ring)
        pill.pack_start(self._ring, False, False, 0)

        self._clock_lbl = Gtk.Label(label="--:--")
        self._clock_lbl.get_style_context().add_class("top-bar-clock")
        self._clock_lbl.set_valign(Gtk.Align.CENTER)
        pill.pack_start(self._clock_lbl, False, False, 0)

        self._eta_lbl = Gtk.Label(label="")
        self._eta_lbl.get_style_context().add_class("top-bar-eta")
        self._eta_lbl.set_valign(Gtk.Align.CENTER)
        self._eta_lbl.set_no_show_all(True)
        pill.pack_start(self._eta_lbl, False, False, 0)

        ev.add(pill)
        self.add(ev)
        self._menu = self._build_menu()
        self._fullscreen_timer = GLib.timeout_add(350, self._poll_fullscreen)
        self.connect("destroy", self._on_pill_destroy)

    def _build_menu(self) -> Gtk.Menu:
        menu = Gtk.Menu()
        items = [
            ("Open Notch", self._on_toggle_notch),
            ("Sync Now", self._on_sync_now),
            ("Sign In: 1337 Attendo", lambda: self._on_open_login("attendo")),
            ("Sign In: 42 Intra", lambda: self._on_open_login("intra")),
            ("Preferences", self._on_open_prefs),
            ("Quit", self._on_quit),
        ]
        for label, cb in items:
            if label in ("Sign In: 1337 Attendo", "Preferences"):
                menu.append(Gtk.SeparatorMenuItem())
            mi = Gtk.MenuItem(label=label)
            mi.connect("activate", lambda *_w, fn=cb: fn())
            menu.append(mi)
        menu.show_all()
        return menu

    def _clear_bg(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        cr.save()
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.restore()
        return False

    def _draw_pill_bg(self, widget: Gtk.Widget, cr: cairo.Context) -> bool:
        alloc = widget.get_allocation()
        w = float(alloc.width)
        h = float(alloc.height)
        if w <= 4 or h <= 4:
            return False
        ear = 9.0
        br = 10.0
        cr.save()
        notch_ear_path(cr, w, h, ear=ear, br=br)
        cr.set_source_rgba(0.0, 0.0, 0.0, 0.96)
        cr.fill()
        cr.set_line_width(1.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.16)
        stroke_notch_ear_outline(cr, w, h, ear=ear, br=br)
        cr.restore()
        return False

    def _draw_ring(self, _area: Gtk.DrawingArea, cr: cairo.Context) -> bool:
        progress = self._state.daily_progress if self._state else 0.0
        status = self._state.status if self._state else "active"
        r, g, b = status_rgb(status)
        cx = cy = 7.0
        rad = 5.2

        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_width(2.0)
        cr.set_source_rgba(1, 1, 1, 0.22)
        cr.arc(cx, cy, rad, 0, 2 * math.pi)
        cr.stroke()

        frac = max(0.0, min(1.0, progress))
        if frac > 0.0:
            cr.set_source_rgb(r, g, b)
            cr.arc(cx, cy, rad, -math.pi / 2, -math.pi / 2 + frac * 2 * math.pi)
            cr.stroke()
        return False

    def _primary_bounds(self) -> tuple[Gdk.Rectangle, Gdk.Rectangle]:
        display = Gdk.Display.get_default()
        mon = display.get_primary_monitor() or display.get_monitor(0)
        return mon.get_geometry(), mon.get_workarea()

    def _reposition(self) -> None:
        geom, work = self._primary_bounds()
        _, nat_w = self.get_preferred_width()
        w = max(84, nat_w)
        if self._config and self._config.pill_offset_x is not None:
            x = geom.x + self._config.pill_offset_x
        elif self._config and self._config.panel_position == "center":
            x = geom.x + (geom.width - w) // 2
        else:
            x = geom.x + (geom.width - w) // 2
        x = max(geom.x + 4, min(geom.x + geom.width - w - 4, x))
        y = max(geom.y, work.y)
        self.move(x, y)

    def _on_press(self, _w: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button == 3:
            self._menu.popup_at_pointer(event)
            return True
        if event.button == 1:
            self._drag_active = True
            self._drag_moved = False
            self._drag_start_root_x = event.x_root
            win_x, _ = self.get_position()
            self._drag_start_win_x = win_x
            return True
        return False

    def _on_motion(self, _w: Gtk.Widget, event: Gdk.EventMotion) -> bool:
        if not self._drag_active:
            return False
        dx = event.x_root - self._drag_start_root_x
        if abs(dx) > 4:
            self._drag_moved = True
        if self._drag_moved:
            geom, work = self._primary_bounds()
            _, nat_w = self.get_preferred_width()
            w = max(84, nat_w)
            nx = max(geom.x + 4, min(geom.x + geom.width - w - 4, int(round(self._drag_start_win_x + dx))))
            self.move(nx, max(geom.y, work.y))
        return True

    def _on_release(self, _w: Gtk.Widget, event: Gdk.EventButton) -> bool:
        if event.button != 1 or not self._drag_active:
            return False
        self._drag_active = False
        if self._drag_moved:
            geom, _ = self._primary_bounds()
            win_x, _ = self.get_position()
            self._on_offset_changed(win_x - geom.x)
        else:
            self._on_toggle_notch()
        return True

    def _on_pill_destroy(self, *_args) -> None:
        if getattr(self, "_fullscreen_timer", 0):
            GLib.source_remove(self._fullscreen_timer)
            self._fullscreen_timer = 0

    def _is_fullscreen_active(self) -> bool:
        screen = self.get_screen()
        if screen is None:
            return False
        mon, _ = self._primary_bounds()
        my_gdk = self.get_window()
        candidates = []
        try:
            aw = screen.get_active_window()
            if aw is not None:
                candidates.append(aw)
        except Exception:
            pass
        try:
            for w in reversed(screen.get_window_stack() or []):
                if w not in candidates:
                    candidates.append(w)
        except Exception:
            pass

        for win in candidates:
            if win is None or win == my_gdk:
                continue
            try:
                hint = win.get_type_hint()
                if hint in (
                    Gdk.WindowTypeHint.DESKTOP,
                    Gdk.WindowTypeHint.DOCK,
                    Gdk.WindowTypeHint.UTILITY,
                ):
                    continue
                state = win.get_state()
                if state & (Gdk.WindowState.ICONIFIED | Gdk.WindowState.WITHDRAWN):
                    continue
                ext = win.get_frame_extents()
                overlaps = (
                    ext.x < mon.x + mon.width
                    and ext.x + ext.width > mon.x
                    and ext.y < mon.y + mon.height
                    and ext.y + ext.height > mon.y
                )
                if not overlaps:
                    continue
                if state & Gdk.WindowState.FULLSCREEN:
                    return True
                if (
                    hint == Gdk.WindowTypeHint.NORMAL
                    and ext.x <= mon.x
                    and ext.y <= mon.y
                    and ext.x + ext.width >= mon.x + mon.width
                    and ext.y + ext.height >= mon.y + mon.height
                ):
                    return True
            except Exception:
                continue
        return False

    def _sync_fullscreen_visibility(self) -> None:
        if self._is_fullscreen_active():
            if self.get_visible():
                self.hide()
        elif not self._ext_active and not self._notch_open and self._state and self._config:
            if self._config.top_bar_mode and not self.get_visible():
                self.update_state(self._state, self._config)

    def _on_screen_changed(self, *_args) -> None:
        self._sync_fullscreen_visibility()

    def _poll_fullscreen(self) -> bool:
        self._sync_fullscreen_visibility()
        return True

    def set_extension_active(self, active: bool) -> None:
        self._ext_active = bool(active)
        if self._ext_active:
            self.hide()
        elif not self._notch_open and self._state and self._config:
            self.update_state(self._state, self._config)

    def set_notch_open(self, open_flag: bool) -> None:
        self._notch_open = bool(open_flag)
        if self._notch_open:
            self.hide()
        elif not self._ext_active and self._state and self._config:
            self.update_state(self._state, self._config)

    def update_state(self, state: DashboardState, config: AppConfig) -> None:
        self._state = state
        self._config = config
        if self._ext_active or self._notch_open or not config.top_bar_mode or self._is_fullscreen_active():
            self.hide()
            return

        today_short = f"{state.today_net_sec // 3600:02d}:{(state.today_net_sec % 3600) // 60:02d}"
        self._clock_lbl.set_text(today_short)
        eta_text = ""
        if config.show_eta_in_bar:
            if state.status == "locked":
                eta_text = "LOCKED"
            elif state.status == "done":
                eta_text = "DONE"
            elif state.status == "off_day":
                eta_text = "OFF"
            elif state.eta_clock:
                eta_text = f"→ {state.eta_clock}"

        if eta_text:
            self._eta_lbl.set_text(eta_text)
            self._eta_lbl.show()
        else:
            self._eta_lbl.hide()

        self._ring.queue_draw()
        if not self.get_visible():
            self.show_all()
        if not self._drag_active:
            self._reposition()
