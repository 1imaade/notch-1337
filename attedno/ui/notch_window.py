"""3-State Dynamic Notch UI (Hover compact strip + Click 2-column expanded sheet)."""

from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Callable

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk

try:
    gi.require_version("GdkX11", "3.0")
    from gi.repository import GdkX11 as _GdkX11
except (ImportError, ValueError):
    _GdkX11 = None

from ..i18n import is_rtl, tr
from ..math_core import compute_session_net_seconds
from ..models import AppConfig, DashboardState
from ..time_utils import casablanca_now, format_hm_compact, format_hms, format_hours_hm
from .brand_kit import (
    BRAND_PALETTE,
    PROFILE_MESH_PALETTES,
    TOP_BAR_RGB,
    CapsuleFillBar,
    CircularAvatar,
    DualArcGauge,
    ElevatedWeekStrip,
    KitGlyph,
    ProfileGlyph,
    TickRulerMeter,
    draw_1337_logo,
    notch_ear_path,
    paint_profile_mesh,
    rounded_rect,
    stroke_notch_ear_outline,
    student_hash,
)

NOTCH_CSS = """
window, .glass-window {
    background-color: transparent;
}

.notch-surface {
    background-color: transparent;
    background-image: none;
    border: none;
    box-shadow: none;
    padding: 12px 28px 14px 28px;
    color: #FFFFFF;
    font-family: "SF Pro Display", "Inter", "Cantarell", "Noto Sans", sans-serif;
}

.notch-surface.profile-bg {
    background-color: transparent;
    background-image: none;
}

.notch-surface.profile-bg .notch-tab-btn {
    color: rgba(255, 255, 255, 0.78);
}

.notch-surface.profile-bg .notch-tab-btn:hover {
    color: #FFFFFF;
}

.notch-surface.profile-bg .notch-tab-btn.active {
    background-color: rgba(255, 255, 255, 0.22);
    color: #FFFFFF;
}

.notch-surface.profile-bg .notch-period-pill,
.notch-surface.profile-bg .notch-dot-btn {
    background-color: rgba(0, 0, 0, 0.24);
    border-color: rgba(255, 255, 255, 0.22);
}

.notch-left-card,
.notch-tab-card {
    background-color: transparent;
    background-image: none;
    border: none;
    padding: 6px 2px 2px 2px;
}

.notch-tab-btn {
    background-color: transparent;
    border: none;
    box-shadow: none;
    border-radius: 8px;
    padding: 4px 8px;
    font-size: 11px;
    font-weight: 600;
    color: rgba(255, 255, 255, 0.56);
    transition: background-color 140ms cubic-bezier(0.23, 1, 0.32, 1), color 140ms ease;
}

.notch-tab-btn:hover {
    color: #FFFFFF;
}

.notch-tab-btn.active {
    background-color: rgba(255, 255, 255, 0.13);
    color: #FFFFFF;
}

.notch-period-pill {
    background-color: rgba(255, 255, 255, 0.07);
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 999px;
    padding: 3px 10px;
    font-family: "SF Mono", "JetBrains Mono", monospace;
    font-size: 10.5px;
    font-weight: 600;
    color: rgba(255, 255, 255, 0.88);
}

.notch-period-pill:hover {
    background-color: rgba(255, 255, 255, 0.14);
}

.notch-demo-pill {
    background-color: rgba(255, 107, 53, 0.16);
    border: 1px solid rgba(255, 107, 53, 0.36);
    color: #FFB296;
}

.notch-demo-pill:hover {
    background-color: rgba(255, 107, 53, 0.28);
}

.notch-locked-pill {
    background-color: rgba(245, 176, 65, 0.16);
    border: 1px solid rgba(245, 176, 65, 0.36);
    color: #FCD385;
}

.notch-dot-btn {
    background-color: rgba(255, 255, 255, 0.08);
    border: none;
    border-radius: 999px;
    min-width: 26px;
    min-height: 26px;
    padding: 0;
    color: #FFFFFF;
}

.notch-dot-btn:hover {
    background-color: rgba(255, 255, 255, 0.16);
}

.notch-dark-pill {
    background-color: rgba(255, 255, 255, 0.10);
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 999px;
    padding: 7px 12px;
    font-size: 11.5px;
    font-weight: 600;
    color: #FFFFFF;
    transition: background-color 140ms cubic-bezier(0.23, 1, 0.32, 1), border-color 140ms ease;
}

.notch-dark-pill:hover {
    background-color: rgba(255, 255, 255, 0.17);
    border-color: rgba(255, 255, 255, 0.18);
}

.notch-dark-pill:active {
    background-color: rgba(255, 255, 255, 0.24);
}

.notch-off-active {
    background-color: rgba(163, 230, 53, 0.22);
    border: 1px solid rgba(163, 230, 53, 0.48);
    color: #ECFCCB;
}

.notch-hero-clock {
    font-family: "SF Pro Display", "Inter", "Cantarell", "Noto Sans", sans-serif;
    font-feature-settings: "tnum";
    font-size: 29px;
    font-weight: 700;
    color: #FFFFFF;
    letter-spacing: -0.6px;
}

.notch-credit-pill {
    background-color: rgba(255, 255, 255, 0.075);
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 999px;
    padding: 3px 9px;
    font-family: "SF Mono", "JetBrains Mono", monospace;
    font-size: 10.5px;
    font-weight: 600;
    color: rgba(255, 255, 255, 0.84);
}

.notch-headline {
    font-size: 13.5px;
    font-weight: 700;
    color: #FFFFFF;
}

.notch-sub {
    font-size: 11px;
    color: rgba(255, 255, 255, 0.60);
}

.notch-mono-sub {
    font-family: "SF Mono", "JetBrains Mono", "Noto Mono", monospace;
    font-size: 11px;
    color: rgba(255, 255, 255, 0.62);
}

.notch-portal-chip {
    background-color: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 999px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
    color: rgba(255, 255, 255, 0.88);
}

.notch-portal-chip:hover {
    background-color: rgba(255, 255, 255, 0.12);
}

.notch-row-item {
    background-color: transparent;
    border-radius: 8px;
    padding: 5px 6px;
}

.notch-row-item:hover {
    background-color: rgba(255, 255, 255, 0.06);
}

.kit-stat-card {
    background-color: rgba(255, 255, 255, 0.065);
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 16px;
    padding: 10px 12px;
}

.kit-row-title {
    font-size: 12px;
    font-weight: 600;
    color: #FFFFFF;
}

.notch-profile-name {
    font-size: 17px;
    font-weight: 700;
    color: #FFFFFF;
    letter-spacing: -0.3px;
}

.notch-profile-sub {
    font-size: 11.5px;
    font-weight: 500;
    color: rgba(255, 255, 255, 0.86);
}

.notch-profile-mesh-card {
    background-color: transparent;
    padding: 6px 2px 2px 2px;
}

.notch-profile-stat {
    font-size: 15px;
    font-weight: 700;
    color: #FFFFFF;
    font-feature-settings: "tnum";
}

.notch-outline-pill {
    background-color: rgba(255, 255, 255, 0.10);
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.56);
    border-radius: 999px;
    min-height: 34px;
    padding: 0px 14px;
    font-size: 12px;
    font-weight: 600;
    color: #FFFFFF;
    box-shadow: none;
    transition: background-color 140ms cubic-bezier(0.23, 1, 0.32, 1), border-color 140ms ease;
}

.notch-outline-pill:hover {
    background-color: rgba(255, 255, 255, 0.18);
    border-color: rgba(255, 255, 255, 0.85);
}

.notch-outline-circle {
    background-color: rgba(255, 255, 255, 0.10);
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.56);
    border-radius: 999px;
    min-width: 34px;
    min-height: 34px;
    padding: 0;
    color: #FFFFFF;
    box-shadow: none;
    transition: background-color 140ms cubic-bezier(0.23, 1, 0.32, 1), border-color 140ms ease;
}

.notch-outline-circle:hover {
    background-color: rgba(255, 255, 255, 0.18);
    border-color: rgba(255, 255, 255, 0.85);
}

.notch-white-cta {
    background-color: #FFFFFF;
    background-image: none;
    border: none;
    border-radius: 999px;
    padding: 5px;
    min-height: 44px;
    box-shadow: none;
    transition: background-color 140ms cubic-bezier(0.23, 1, 0.32, 1);
}

.notch-white-cta:hover {
    background-color: #E8E8EC;
}

.notch-white-cta:active {
    background-color: #D4D4DA;
}

.notch-white-cta-label {
    font-size: 13px;
    font-weight: 600;
    color: #090A0D;
}

.notch-black-circle {
    background-color: #050507;
    border-radius: 999px;
    min-width: 34px;
    min-height: 34px;
}
"""

_NOTCH_CSS_INSTALLED = False


def install_notch_css() -> None:
    global _NOTCH_CSS_INSTALLED
    if _NOTCH_CSS_INSTALLED:
        return
    screen = Gdk.Screen.get_default()
    if screen is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_data(NOTCH_CSS.encode("utf-8"))
    Gtk.StyleContext.add_provider_for_screen(
        screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )
    _NOTCH_CSS_INSTALLED = True


class NotchRingBadge(Gtk.DrawingArea):
    """Crisp circular progress ring with centered integer percentage."""

    def __init__(self, size: int = 48) -> None:
        super().__init__()
        self._progress = 0.0
        self._target_progress = 0.0
        self._anim_from = 0.0
        self._anim_start = 0.0
        self._anim_timer = 0
        self._initialized = False
        self._status = "active"
        self._center_text = "0%"
        self.set_size_request(size, size)
        self.connect("draw", self._on_draw)
        self.connect("destroy", lambda *_: self._stop_anim())

    def _stop_anim(self) -> None:
        if self._anim_timer:
            GLib.source_remove(self._anim_timer)
            self._anim_timer = 0

    def _tick_anim(self) -> bool:
        elapsed = time.monotonic() - self._anim_start
        t = min(1.0, max(0.0, elapsed / 0.22))
        eased = 1.0 - (1.0 - t) ** 3
        self._progress = self._anim_from + (self._target_progress - self._anim_from) * eased
        self.queue_draw()
        if t >= 1.0:
            self._progress = self._target_progress
            self._anim_timer = 0
            return False
        return True

    def set_data(self, progress: float, status: str, center_text: str) -> None:
        target = max(0.0, min(1.0, progress))
        self._status = status
        self._center_text = center_text
        if not self._initialized or abs(target - self._progress) <= 0.002:
            self._stop_anim()
            self._progress = target
            self._target_progress = target
            self._initialized = True
            self.queue_draw()
            return
        self._target_progress = target
        self._anim_from = self._progress
        self._anim_start = time.monotonic()
        if not self._anim_timer:
            self._anim_timer = GLib.timeout_add(16, self._tick_anim)

    def replay(self, duration: float = 0.26) -> None:
        if self._target_progress <= 0.01:
            return
        self._stop_anim()
        self._progress = 0.0
        self._anim_from = 0.0
        self._anim_start = time.monotonic()
        self._anim_timer = GLib.timeout_add(16, self._tick_anim)
        self.queue_draw()

    def _on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        cx = alloc.width / 2.0
        cy = alloc.height / 2.0
        rad = min(alloc.width, alloc.height) / 2.0 - 4.0

        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_width(4.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.16)
        cr.arc(cx, cy, rad, 0, 2 * math.pi)
        cr.stroke()

        if self._progress > 0.01:
            start = -math.pi / 2.0
            end = start + 2.0 * math.pi * self._progress
            if self._status == "locked":
                cr.set_source_rgba(*BRAND_PALETTE["amber"], 0.98)
            elif self._status == "done":
                cr.set_source_rgba(*BRAND_PALETTE["mint"], 0.98)
            else:
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.96)
            cr.arc(cx, cy, rad, start, end)
            cr.stroke()

        cr.select_font_face("SF Pro Display", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(12.5)
        ext = cr.text_extents(self._center_text)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.98)
        cr.move_to(cx - ext.width / 2.0 - ext.x_bearing, cy + ext.height / 2.0 - 1.0)
        cr.show_text(self._center_text)
        return False


class ColorRingBullet(Gtk.DrawingArea):
    """Colored hollow ring bullet for Sessions rows."""

    def __init__(self, rgba: tuple[float, float, float, float]) -> None:
        super().__init__()
        self._rgba = rgba
        self.set_size_request(14, 14)
        self.connect("draw", self._on_draw)

    def _on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        cr.set_line_width(1.7)
        cr.set_source_rgba(*self._rgba)
        cr.arc(7.0, 7.0, 4.8, 0, 2 * math.pi)
        cr.stroke()
        return False


class NotchWindow(Gtk.Window):
    """Top-center flush Dynamic Notch with single direct 4-tab sheet."""

    def __init__(
        self,
        *,
        on_refresh: Callable[[], None],
        on_open_prefs: Callable[[], None],
        on_open_login: Callable[[str], None],
        on_toggle_off_today: Callable[[], None],
        on_toggle_off_date: Callable[[str], None] | None = None,
        on_exit_demo: Callable[[], None] | None = None,
        on_visibility_changed: Callable[[bool], None] | None = None,
        is_pointer_over_trigger: Callable[[int, int], bool] | None = None,
    ) -> None:
        super().__init__(type=Gtk.WindowType.TOPLEVEL)
        install_notch_css()
        self._on_refresh = on_refresh
        self._on_open_prefs = on_open_prefs
        self._on_open_login = on_open_login
        self._on_toggle_off_today = on_toggle_off_today
        self._on_toggle_off_date = on_toggle_off_date
        self._on_exit_demo = on_exit_demo
        self._on_visibility_changed = on_visibility_changed
        self._is_pointer_over_trigger = is_pointer_over_trigger
        self._mode = "expanded"
        self._closing = False
        self._open_delay_id = 0
        self._close_fallback_id = 0
        self._last_shown_mono = 0.0
        self._pointer_guard_id = 0
        self._pointer_was_inside = False
        self._outside_since = 0.0
        self._prev_btn_down = False
        self._intro_timer = 0
        self._intro_start = 0.0
        self._intro_progress = 1.0
        self._intro_played = False
        self._active_tab = "now"
        self._tab_seen: set[str] = set()
        self._last_sessions_sig: tuple | None = None
        self._last_profile_sig: tuple | None = None
        self._last_window_w = 0
        self._profile_bg_alpha = 0.0
        self._bg_anim_from = 0.0
        self._bg_anim_to = 0.0
        self._bg_anim_start = 0.0
        self._bg_anim_timer = 0
        self._morph_t = 1.0
        self._morph_from = 1.0
        self._morph_to = 1.0
        self._morph_start = 0.0
        self._morph_dur = 0.21
        self._morph_timer = 0
        self.connect("destroy", self._on_window_destroy)
        self.connect("hide", self._on_window_hide)

        self.set_title("notch | 1337")
        self.set_decorated(False)
        self.set_resizable(False)
        self.set_position(Gtk.WindowPosition.NONE)
        self.set_skip_taskbar_hint(True)
        self.set_skip_pager_hint(True)
        self.set_keep_above(True)
        self.set_type_hint(Gdk.WindowTypeHint.UTILITY)
        self.set_app_paintable(True)
        screen = self.get_screen()
        if screen and screen.get_rgba_visual():
            self.set_visual(screen.get_rgba_visual())
        self.connect("draw", self._clear_bg)
        self.connect("key-press-event", self._on_key)
        self.connect("focus-out-event", self._on_focus_out)
        self.connect("size-allocate", self._on_size_allocate)

        self._root_stack = Gtk.Stack()
        self._root_stack.set_transition_type(
            Gtk.StackTransitionType.CROSSFADE if self._animations_enabled() else Gtk.StackTransitionType.NONE
        )
        self._root_stack.set_transition_duration(220 if self._animations_enabled() else 0)
        self._root_stack.set_vhomogeneous(False)
        self._root_stack.set_hhomogeneous(False)
        self._root_stack.set_interpolate_size(True)
        self._root_stack.add_named(self._build_expanded_sheet(), "expanded")
        self._root_stack.add_named(self._build_intro_sheet(), "intro")
        self._root_stack.set_visible_child_name("expanded")

        self._revealer = Gtk.Revealer()
        self._revealer.set_transition_type(Gtk.RevealerTransitionType.NONE)
        self._revealer.set_transition_duration(0)
        self._revealer.set_reveal_child(True)
        self._revealer.add(self._root_stack)
        self.add(self._revealer)

    def _clear_bg(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        cr.save()
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.restore()
        return False

    @staticmethod
    def _animations_enabled() -> bool:
        settings = Gtk.Settings.get_default()
        if settings is None:
            return True
        try:
            return bool(settings.get_property("gtk-enable-animations"))
        except Exception:
            return True

    def _on_window_destroy(self, *_args) -> None:
        self._stop_pointer_guard()
        if getattr(self, "_close_fallback_id", 0):
            GLib.source_remove(self._close_fallback_id)
            self._close_fallback_id = 0
        if self._open_delay_id:
            GLib.source_remove(self._open_delay_id)
            self._open_delay_id = 0
        if self._bg_anim_timer:
            GLib.source_remove(self._bg_anim_timer)
            self._bg_anim_timer = 0
        if self._morph_timer:
            GLib.source_remove(self._morph_timer)
            self._morph_timer = 0
        if self._intro_timer:
            GLib.source_remove(self._intro_timer)
            self._intro_timer = 0

    def _on_key(self, _w: Gtk.Widget, ev: Gdk.EventKey) -> bool:
        if ev.keyval == Gdk.KEY_Escape:
            self._finish_intro(skip_to_expanded=False)
            self.hide_smooth()
            return True
        if self._root_stack.get_visible_child_name() == "intro":
            if ev.keyval in (Gdk.KEY_space, Gdk.KEY_Return, Gdk.KEY_KP_Enter):
                self._finish_intro(skip_to_expanded=True)
                return True
        if ev.keyval == Gdk.KEY_1:
            self._finish_intro(skip_to_expanded=True)
            self._switch_tab("now")
            return True
        if ev.keyval == Gdk.KEY_2:
            self._finish_intro(skip_to_expanded=True)
            self._switch_tab("week")
            return True
        if ev.keyval == Gdk.KEY_3:
            self._finish_intro(skip_to_expanded=True)
            self._switch_tab("stats")
            return True
        if ev.keyval == Gdk.KEY_4:
            self._finish_intro(skip_to_expanded=True)
            self._switch_tab("sessions")
            return True
        if ev.keyval == Gdk.KEY_5:
            self._finish_intro(skip_to_expanded=True)
            self._switch_tab("profile")
            return True
        if ev.keyval in (Gdk.KEY_Left, Gdk.KEY_bracketleft):
            self._finish_intro(skip_to_expanded=True)
            self._step_tab(-1)
            return True
        if ev.keyval in (Gdk.KEY_Right, Gdk.KEY_bracketright):
            self._finish_intro(skip_to_expanded=True)
            self._step_tab(1)
            return True
        if ev.keyval in (Gdk.KEY_r, Gdk.KEY_R):
            self._on_refresh()
            return True
        return False

    def _notify_visibility(self, visible: bool) -> None:
        if self._on_visibility_changed:
            self._on_visibility_changed(visible)

    def _on_window_hide(self, *_args) -> None:
        self._stop_pointer_guard()
        self._notify_visibility(False)

    def _current_btn_down(self) -> bool:
        display = Gdk.Display.get_default()
        screen = self.get_screen()
        if display is None or screen is None:
            return False
        seat = display.get_default_seat()
        ptr = seat.get_pointer() if seat else None
        root = screen.get_root_window()
        if ptr is None or root is None:
            return False
        try:
            _, _px, _py, mask = root.get_device_position(ptr)
            btn_mask = (
                Gdk.ModifierType.BUTTON1_MASK
                | Gdk.ModifierType.BUTTON2_MASK
                | Gdk.ModifierType.BUTTON3_MASK
            )
            return bool(mask & btn_mask)
        except Exception:
            return False

    def _start_pointer_guard(self) -> None:
        self._stop_pointer_guard()
        self._pointer_was_inside = False
        self._outside_since = 0.0
        # Seed with current button state so opening via click never triggers a false outside press.
        self._prev_btn_down = self._current_btn_down()
        self._pointer_guard_id = GLib.timeout_add(65, self._poll_pointer_guard)

    def _stop_pointer_guard(self) -> None:
        if getattr(self, "_pointer_guard_id", 0):
            GLib.source_remove(self._pointer_guard_id)
            self._pointer_guard_id = 0
        self._pointer_was_inside = False
        self._outside_since = 0.0
        self._prev_btn_down = False

    def _poll_pointer_guard(self) -> bool:
        if self._closing or not self.get_visible():
            self._pointer_guard_id = 0
            return False
        display = Gdk.Display.get_default()
        screen = self.get_screen()
        if display is None or screen is None:
            return True
        seat = display.get_default_seat()
        ptr = seat.get_pointer() if seat else None
        root = screen.get_root_window()
        if ptr is None or root is None:
            return True

        _, px, py, mask = root.get_device_position(ptr)
        wx, wy = self.get_position()
        ww, wh = self.get_size()
        margin = 24
        inside = (wx - margin <= px <= wx + ww + margin) and (0 <= py <= wy + wh + margin)
        now_m = time.monotonic()
        btn_mask = (
            Gdk.ModifierType.BUTTON1_MASK
            | Gdk.ModifierType.BUTTON2_MASK
            | Gdk.ModifierType.BUTTON3_MASK
        )
        btn_down = bool(mask & btn_mask)
        fresh_press = btn_down and (not self._prev_btn_down)
        self._prev_btn_down = btn_down

        if inside:
            self._pointer_was_inside = True
            self._outside_since = 0.0
            return True

        # Only close on an explicit click outside (ignoring drags or clicks on the inside-bar trigger).
        if (now_m - self._last_shown_mono) >= 0.25 and fresh_press:
            if self._is_pointer_over_trigger and self._is_pointer_over_trigger(px, py):
                return True
            self.hide_smooth()
            self._pointer_guard_id = 0
            return False
        return True

    def _on_focus_out(self, _w: Gtk.Widget, _ev: Gdk.EventFocus) -> bool:
        # Ignore spurious X11 focus-out events (notifications, Alt+Space release, tooltips);
        # closing is handled cleanly by pointer click-away, hover-away, Escape, or the bar trigger.
        return False

    def _on_size_allocate(self, _w: Gtk.Widget, alloc: Gdk.Rectangle) -> None:
        if not self.get_visible() or self._closing or alloc.width <= 0:
            return
        self._last_window_w = alloc.width
        display = Gdk.Display.get_default()
        if display is None:
            return
        mon = display.get_primary_monitor() or (display.get_monitor(0) if display.get_n_monitors() > 0 else None)
        if mon is None:
            return
        geom = mon.get_geometry()
        work = mon.get_workarea()
        x = geom.x + (geom.width - alloc.width) // 2
        y = max(geom.y, work.y)
        cur_x, cur_y = self.get_position()
        if abs(cur_x - x) > 1 or abs(cur_y - y) > 1:
            GLib.idle_add(lambda nx=x, ny=y: (self.move(nx, ny), False)[1] if self.get_visible() else False)

    def _present_now(self) -> None:
        win = self.get_window()
        if win is not None and _GdkX11 is not None:
            try:
                if isinstance(win, _GdkX11.X11Window):
                    self.present_with_time(_GdkX11.x11_get_server_time(win))
                    return
            except Exception:
                pass
        self.present()

    def _step_tab(self, delta: int) -> None:
        order = ("now", "week", "stats", "sessions", "profile")
        cur = getattr(self, "_active_tab", "now")
        idx = order.index(cur) if cur in order else 0
        nxt = max(0, min(len(order) - 1, idx + delta))
        if nxt != idx:
            self._switch_tab(order[nxt])

    def _apply_morph_visuals(self) -> None:
        t = max(0.0, min(1.0, self._morph_t))
        content_alpha = max(0.0, min(1.0, (t - 0.86) / 0.14))
        if hasattr(self, "_hdr_ev"):
            self._hdr_ev.set_opacity(content_alpha)
        if hasattr(self, "_right_stack"):
            self._right_stack.set_opacity(content_alpha)
        if hasattr(self, "_intro_area"):
            self._intro_area.set_opacity(content_alpha)
        if hasattr(self, "_e_shell"):
            self._e_shell.queue_draw()
        if hasattr(self, "_intro_shell"):
            self._intro_shell.queue_draw()

    def _tick_morph(self) -> bool:
        elapsed = time.monotonic() - self._morph_start
        p = min(1.0, max(0.0, elapsed / max(0.01, self._morph_dur)))
        # Ease-out quartic on open for fluid deceleration; smooth cubic on close
        if self._morph_to >= self._morph_from:
            eased = 1.0 - (1.0 - p) ** 4
        else:
            eased = 1.0 - (1.0 - p) ** 3
        self._morph_t = self._morph_from + (self._morph_to - self._morph_from) * eased
        self._apply_morph_visuals()
        if p >= 1.0:
            self._morph_t = self._morph_to
            self._morph_timer = 0
            self._apply_morph_visuals()
            if self._closing and self._morph_to <= 0.001:
                self._finish_hide()
            return False
        return True

    def _start_morph(self, target: float, duration_sec: float, instant: bool = False) -> None:
        if self._morph_timer:
            GLib.source_remove(self._morph_timer)
            self._morph_timer = 0
        if instant or not self._animations_enabled():
            self._morph_t = target
            self._morph_from = target
            self._morph_to = target
            self._apply_morph_visuals()
            if self._closing and target <= 0.001:
                self._finish_hide()
            return
        self._morph_from = self._morph_t
        self._morph_to = target
        self._morph_dur = max(0.05, duration_sec)
        self._morph_start = time.monotonic()
        self._apply_morph_visuals()
        self._morph_timer = GLib.timeout_add(16, self._tick_morph)

    def _finish_hide(self) -> None:
        if self._morph_timer:
            GLib.source_remove(self._morph_timer)
            self._morph_timer = 0
        if getattr(self, "_close_fallback_id", 0):
            GLib.source_remove(self._close_fallback_id)
            self._close_fallback_id = 0
        self._closing = False
        self._morph_t = 0.0
        self._tab_seen.clear()
        self.hide()

    def hide_smooth(self) -> None:
        if self._open_delay_id:
            GLib.source_remove(self._open_delay_id)
            self._open_delay_id = 0
        self._finish_intro(skip_to_expanded=False)
        if not self.get_visible():
            return
        if self._closing:
            return
        self._closing = True
        self._start_morph(0.0, 0.19, instant=False)

    @staticmethod
    def _draw_1337_logo(cr: cairo.Context, x: float, y: float, h: float = 23.0, alpha: float = 1.0) -> float:
        """Draw authentic geometric chamfered 1337 school logo numerals and return total width."""
        return draw_1337_logo(cr, x, y, h=h, alpha=alpha)

    def _build_intro_sheet(self) -> Gtk.Box:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.set_size_request(480, -1)
        outer.set_margin_bottom(24)
        outer.set_margin_start(12)
        outer.set_margin_end(12)

        shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        shell.set_app_paintable(True)
        shell.get_style_context().add_class("notch-surface")
        shell.connect("draw", self._draw_intro_shell)
        self._intro_shell = shell

        ev = Gtk.EventBox()
        ev.set_visible_window(False)
        ev.connect("button-press-event", lambda *_: (self._finish_intro(skip_to_expanded=True), True)[1])

        self._intro_area = Gtk.DrawingArea()
        self._intro_area.set_size_request(408, 198)
        self._intro_area.connect("draw", self._draw_intro)
        ev.add(self._intro_area)
        shell.pack_start(ev, True, True, 0)
        outer.pack_start(shell, True, True, 0)
        return outer

    def _draw_intro(self, widget: Gtk.Widget, cr: cairo.Context) -> bool:
        alloc = widget.get_allocation()
        w = float(alloc.width)
        h = float(alloc.height)
        if w <= 2 or h <= 2:
            return False

        t = max(0.0, min(1.0, self._intro_progress))
        cx = w / 2.0
        cy = h / 2.0

        # Beat 1 (0.00 -> 0.18, ~480ms): "notch" appears centered smoothly
        p_in = min(1.0, t / 0.18)
        e_in = 1.0 - (1.0 - p_in) ** 4

        # Beat 2 (0.28 -> 0.48, ~530ms after calm center hold): "notch" glides smoothly left
        p_move = max(0.0, min(1.0, (t - 0.28) / 0.20))
        if p_move < 0.5:
            e_move = 8.0 * (p_move ** 4)
        else:
            e_move = 1.0 - ((-2.0 * p_move + 2.0) ** 4) / 2.0

        # Beat 3 (0.43 -> 0.63, overlapping tail of left glide): "|" + "1337" arrive cleanly
        p_bar = max(0.0, min(1.0, (t - 0.43) / 0.12))
        e_bar = 1.0 - (1.0 - p_bar) ** 4

        p_logo = max(0.0, min(1.0, (t - 0.47) / 0.17))
        e_logo = 1.0 - (1.0 - p_logo) ** 4

        # Beat 4 (0.91 -> 1.00, after ~740ms steady hold): gentle fade-out before dashboard arrives
        p_out = max(0.0, min(1.0, (t - 0.91) / 0.09))
        e_out = 1.0 - (p_out * p_out * (3.0 - 2.0 * p_out))
        sc_out = 1.0 - 0.02 * (1.0 - e_out)

        fo = cairo.FontOptions()
        fo.set_antialias(cairo.ANTIALIAS_GRAY)
        fo.set_hint_style(cairo.HINT_STYLE_NONE)
        cr.set_font_options(fo)
        cr.select_font_face("SF Pro Display", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(27.0)
        n_ext = cr.text_extents("notch")
        notch_w = n_ext.width
        logo_h = 23.0
        logo_w = (12.2 + 4.6 + 17.5 + 4.6 + 17.5 + 4.6 + 18.0) * (logo_h / 26.0)
        gap_bar = 14.0
        total_w = notch_w + gap_bar + 2.0 + gap_bar + logo_w

        start_notch_x = cx - notch_w / 2.0
        final_notch_x = cx - total_w / 2.0
        cur_notch_x = start_notch_x + (final_notch_x - start_notch_x) * e_move

        # Subtle scale settle on entrance aligned visually on midline
        sc = (0.92 + 0.08 * e_in) * sc_out
        cr.save()
        cr.translate(cur_notch_x + notch_w / 2.0, cy)
        cr.scale(sc, sc)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.98 * e_in * e_out)
        cr.move_to(-notch_w / 2.0 - n_ext.x_bearing, -(n_ext.y_bearing + n_ext.height / 2.0))
        cr.show_text("notch")
        cr.restore()

        # Vertical "|" separator
        if e_bar > 0.01:
            bar_x = final_notch_x + notch_w + gap_bar
            bar_h = 25.0 * e_bar * sc_out
            cr.set_line_cap(cairo.LINE_CAP_ROUND)
            cr.set_line_width(2.0)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.44 * e_bar * e_out)
            cr.move_to(bar_x, cy - bar_h / 2.0)
            cr.line_to(bar_x, cy + bar_h / 2.0)
            cr.stroke()

        # Custom 1337 School geometric logo
        if e_logo > 0.01:
            logo_x = final_notch_x + notch_w + gap_bar + 2.0 + gap_bar + (1.0 - e_logo) * 16.0
            logo_sc = (0.96 + 0.04 * e_logo) * sc_out
            self._draw_1337_logo(
                cr,
                logo_x,
                cy - (logo_h * logo_sc) / 2.0,
                h=logo_h * logo_sc,
                alpha=0.98 * e_logo * e_out,
            )

        return False

    def _finish_intro(self, skip_to_expanded: bool = True) -> None:
        if self._intro_timer:
            GLib.source_remove(self._intro_timer)
            self._intro_timer = 0
        self._intro_progress = 1.0
        if skip_to_expanded and self._root_stack.get_visible_child_name() != "expanded":
            self._root_stack.set_visible_child_name("expanded")
            self._tab_seen.clear()
            self._tab_seen.add(self._active_tab)
            self._replay_tab_widgets(self._active_tab)

    def _start_intro(self) -> None:
        if self._intro_timer:
            GLib.source_remove(self._intro_timer)
            self._intro_timer = 0
        self._intro_played = True
        self._intro_progress = 0.0
        self._intro_start = time.monotonic()
        self._root_stack.set_transition_duration(0)
        self._root_stack.set_visible_child_name("intro")
        self._root_stack.set_transition_duration(200 if self._animations_enabled() else 0)
        self._intro_area.queue_draw()

        def _tick() -> bool:
            elapsed = time.monotonic() - self._intro_start
            t = min(1.0, max(0.0, elapsed / 1.65))
            self._intro_progress = t
            self._intro_area.queue_draw()
            if t >= 1.0:
                self._intro_timer = 0
                self._finish_intro(skip_to_expanded=True)
                return False
            return True

        self._intro_timer = GLib.timeout_add(16, _tick)

    def show_intro_preview(self, progress: float = 0.85) -> None:
        """Render the notch | 1337 lockup cleanly for static inspection."""
        if self._intro_timer:
            GLib.source_remove(self._intro_timer)
            self._intro_timer = 0
        self._intro_progress = progress
        self._root_stack.set_transition_duration(0)
        self._root_stack.set_visible_child_name("intro")
        self._revealer.set_transition_duration(0)
        self._revealer.set_reveal_child(True)
        self.show_all()
        self._intro_area.queue_draw()

    def _build_expanded_sheet(self) -> Gtk.Box:
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        outer.set_size_request(480, -1)
        outer.set_margin_bottom(24)
        outer.set_margin_start(12)
        outer.set_margin_end(12)

        self._e_shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        self._e_shell.set_app_paintable(True)
        self._e_shell.get_style_context().add_class("notch-surface")
        self._e_shell.connect("draw", self._draw_shell_surface)

        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        self._tab_now = Gtk.Button(label="Today")
        self._tab_week = Gtk.Button(label="Week")
        self._tab_stats = Gtk.Button(label="Stats")
        self._tab_sess = Gtk.Button(label="Sessions")
        self._tab_prof = Gtk.Button(label="Profile")
        for b in (self._tab_now, self._tab_week, self._tab_stats, self._tab_sess, self._tab_prof):
            b.get_style_context().add_class("notch-tab-btn")
            hdr.pack_start(b, False, False, 0)
        self._tab_now.get_style_context().add_class("active")
        self._tab_now.connect("clicked", lambda *_: self._switch_tab("now"))
        self._tab_week.connect("clicked", lambda *_: self._switch_tab("week"))
        self._tab_stats.connect("clicked", lambda *_: self._switch_tab("stats"))
        self._tab_sess.connect("clicked", lambda *_: self._switch_tab("sessions"))
        self._tab_prof.connect("clicked", lambda *_: self._switch_tab("profile"))

        self._e_period_chip = Gtk.Button(label="Period · 0%")
        self._e_period_chip.get_style_context().add_class("notch-period-pill")
        self._e_period_chip.connect("clicked", self._on_header_chip_clicked)

        prefs_btn = Gtk.Button()
        prefs_btn.get_style_context().add_class("notch-dot-btn")
        prefs_btn.add(KitGlyph("gear", 13))
        prefs_btn.set_tooltip_text("Preferences")
        prefs_btn.connect("clicked", lambda *_: (self.hide_smooth(), self._on_open_prefs()))

        close_btn = Gtk.Button()
        close_btn.get_style_context().add_class("notch-dot-btn")
        close_btn.add(KitGlyph("close", 12))
        close_btn.set_tooltip_text("Close")
        close_btn.connect("clicked", lambda *_: self.hide_smooth())

        hdr.pack_end(close_btn, False, False, 0)
        hdr.pack_end(prefs_btn, False, False, 0)
        hdr.pack_end(self._e_period_chip, False, False, 2)
        self._hdr_ev = Gtk.EventBox()
        self._hdr_ev.set_visible_window(False)
        self._hdr_ev.add_events(Gdk.EventMask.SCROLL_MASK | Gdk.EventMask.SMOOTH_SCROLL_MASK)
        self._hdr_ev.connect("scroll-event", self._on_header_scroll)
        self._hdr_ev.add(hdr)
        self._e_shell.pack_start(self._hdr_ev, False, False, 0)

        # Single-column Tab Stack: Today | Week | Stats | Sessions | Profile
        self._right_stack = Gtk.Stack()
        self._right_stack.set_transition_type(
            Gtk.StackTransitionType.SLIDE_LEFT_RIGHT if self._animations_enabled() else Gtk.StackTransitionType.NONE
        )
        self._right_stack.set_transition_duration(140 if self._animations_enabled() else 0)
        self._right_stack.set_vhomogeneous(False)
        self._right_stack.set_interpolate_size(True)
        self._right_stack.add_named(self._build_today_card(), "now")
        self._right_stack.add_named(self._build_right_now(), "week")
        self._right_stack.add_named(self._build_right_stats(), "stats")
        self._right_stack.add_named(self._build_right_sessions(), "sessions")
        self._right_stack.add_named(self._build_profile_tab(), "profile")

        self._e_shell.pack_start(self._right_stack, True, True, 0)

        outer.pack_start(self._e_shell, True, True, 0)
        return outer

    def _build_today_card(self) -> Gtk.Box:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        card.get_style_context().add_class("notch-left-card")

        hero = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14)
        hero.set_valign(Gtk.Align.CENTER)

        self._e_ring = NotchRingBadge(size=56)
        self._e_ring.set_valign(Gtk.Align.CENTER)

        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=1)
        info.set_valign(Gtk.Align.CENTER)

        self._e_kicker = Gtk.Label(label="imaade · On Track", xalign=0)
        self._e_kicker.get_style_context().add_class("notch-sub")

        self._e_clock = Gtk.Label(label="03:07:00", xalign=0)
        self._e_clock.get_style_context().add_class("notch-hero-clock")

        info.pack_start(self._e_kicker, False, False, 0)
        info.pack_start(self._e_clock, False, False, 0)

        self._e_credit_line = Gtk.Label(label="1h · +1h in 45m", xalign=1)
        self._e_credit_line.get_style_context().add_class("notch-credit-pill")
        self._e_credit_line.set_valign(Gtk.Align.START)

        hero.pack_start(self._e_ring, False, False, 0)
        hero.pack_start(info, True, True, 0)
        hero.pack_end(self._e_credit_line, False, False, 0)

        # Brand Kit Image 2 tactile capsule goal bar with crisp hairline thumb
        self._today_capsule = CapsuleFillBar(height=34)

        btn_pair = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self._e_sync_btn = Gtk.Button(label="↻ Sync")
        self._e_sync_btn.get_style_context().add_class("notch-dark-pill")
        self._e_sync_btn.connect("clicked", lambda *_: self._on_refresh())

        self._e_off_btn = Gtk.Button(label="Off Day")
        self._e_off_btn.get_style_context().add_class("notch-dark-pill")
        self._e_off_btn.connect("clicked", lambda *_: self._on_toggle_off_today())

        btn_pair.pack_start(self._e_sync_btn, True, True, 0)
        btn_pair.pack_start(self._e_off_btn, True, True, 0)

        card.pack_start(hero, False, False, 0)
        card.pack_start(self._today_capsule, False, False, 0)
        card.pack_start(btn_pair, False, False, 0)
        return card

    def _build_right_now(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        box.get_style_context().add_class("notch-tab-card")

        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        self._rn_title = Gtk.Label(label="Today Pace", xalign=0)
        self._rn_title.get_style_context().add_class("notch-sub")
        self._rn_meta = Gtk.Label(label="3h credited · +1h in 28m", xalign=1)
        self._rn_meta.get_style_context().add_class("notch-mono-sub")
        top.pack_start(self._rn_title, True, True, 0)
        top.pack_end(self._rn_meta, False, False, 0)
        box.pack_start(top, False, False, 0)

        # Coral Tick-Ruler for Today Pace
        self._tick_ruler = TickRulerMeter(tick_count=22)
        box.pack_start(self._tick_ruler, False, False, 0)

        # Capsule Bar for Attendo Period
        self._capsule_bar = CapsuleFillBar(height=30)
        box.pack_start(self._capsule_bar, False, False, 0)

        # Quiet discoverability cue for interactive week tiles
        wk_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        wk_lbl = Gtk.Label(label="This Week", xalign=0)
        wk_lbl.get_style_context().add_class("notch-sub")
        wk_hint = Gtk.Label(label="Click day = Off", xalign=1)
        wk_hint.get_style_context().add_class("notch-mono-sub")
        wk_hint.set_opacity(0.68)
        wk_hdr.pack_start(wk_lbl, True, True, 0)
        wk_hdr.pack_end(wk_hint, False, False, 0)
        box.pack_start(wk_hdr, False, False, 0)

        # Interactive 7-day squircles (click to toggle Off-Day)
        self._week_strip = ElevatedWeekStrip(on_day_click=self._handle_day_click)
        box.pack_start(self._week_strip, False, False, 0)

        # Separate clickable portal chips
        bot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._intra_chip = Gtk.Button(label="42 Intra · Link")
        self._intra_chip.get_style_context().add_class("notch-portal-chip")
        self._intra_chip.connect("clicked", lambda *_: (self.hide_smooth(), self._on_open_login("intra")))

        self._attendo_chip = Gtk.Button(label="Attendo · Link")
        self._attendo_chip.get_style_context().add_class("notch-portal-chip")
        self._attendo_chip.connect("clicked", lambda *_: (self.hide_smooth(), self._on_open_login("attendo")))

        bot.pack_start(self._intra_chip, False, False, 0)
        bot.pack_start(self._attendo_chip, False, False, 0)
        box.pack_end(bot, False, False, 0)
        return box

    def _handle_day_click(self, date_iso: str) -> None:
        if self._on_toggle_off_date:
            self._on_toggle_off_date(date_iso)

    def _build_right_stats(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        box.get_style_context().add_class("notch-tab-card")
        self._st_period = Gtk.Label(label="Attendo Period · 12-14 → 12-20", xalign=0)
        self._st_period.get_style_context().add_class("notch-sub")
        box.pack_start(self._st_period, False, False, 0)

        self._gauge = DualArcGauge()
        self._gauge.set_size_request(240, 96)
        box.pack_start(self._gauge, False, False, 0)

        self._st_legend = Gtk.Label(xalign=0.5)
        self._st_legend.get_style_context().add_class("notch-mono-sub")
        self._st_legend.set_markup(
            "<span foreground='#F5B041'>●</span> Period 0%  ·  <span foreground='#E05CE0'>●</span> Today 0%"
        )
        box.pack_start(self._st_legend, False, False, 0)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.set_homogeneous(True)
        self._st_net = self._mini_stat("Period Net", "0h")
        self._st_cred = self._mini_stat("Daily Pace", "0h/d")
        self._st_rem = self._mini_stat("Remaining", "30h")
        row.pack_start(self._st_net[0], True, True, 0)
        row.pack_start(self._st_cred[0], True, True, 0)
        row.pack_start(self._st_rem[0], True, True, 0)
        box.pack_start(row, False, False, 0)
        return box

    def _mini_stat(self, lbl: str, val: str) -> tuple[Gtk.Box, Gtk.Label]:
        c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        c.get_style_context().add_class("kit-stat-card")
        t = Gtk.Label(label=lbl, xalign=0)
        t.get_style_context().add_class("notch-sub")
        v = Gtk.Label(label=val, xalign=0)
        v.get_style_context().add_class("notch-headline")
        c.pack_start(t, False, False, 0)
        c.pack_start(v, False, False, 0)
        return c, v

    def _build_right_sessions(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        box.get_style_context().add_class("notch-tab-card")
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        t = Gtk.Label(label="Recent Sessions", xalign=0)
        t.get_style_context().add_class("notch-sub")
        self._rs_summary = Gtk.Label(label="Week 0h · Month 0h", xalign=1)
        self._rs_summary.get_style_context().add_class("notch-mono-sub")
        hdr.pack_start(t, True, True, 0)
        hdr.pack_end(self._rs_summary, False, False, 0)
        box.pack_start(hdr, False, False, 0)

        self._sess_list = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=5)
        box.pack_start(self._sess_list, True, True, 0)
        foot = Gtk.Label(label="Locks pause automatically · Only active time counts", xalign=0)
        foot.get_style_context().add_class("notch-sub")
        foot.set_opacity(0.65)
        box.pack_end(foot, False, False, 0)
        return box

    _PROFILE_MESH_PALETTES = PROFILE_MESH_PALETTES
    _student_hash = staticmethod(student_hash)

    def _on_header_scroll(self, _w: Gtk.Widget, ev: Gdk.EventScroll) -> bool:
        if ev.direction in (Gdk.ScrollDirection.UP, Gdk.ScrollDirection.LEFT):
            self._step_tab(-1)
            return True
        if ev.direction in (Gdk.ScrollDirection.DOWN, Gdk.ScrollDirection.RIGHT):
            self._step_tab(1)
            return True
        if ev.direction == Gdk.ScrollDirection.SMOOTH:
            ok, dx, dy = ev.get_scroll_deltas()
            if ok:
                delta = dx if abs(dx) >= abs(dy) else dy
                if delta < -0.35:
                    self._step_tab(-1)
                    return True
                if delta > 0.35:
                    self._step_tab(1)
                    return True
        return False

    def _paint_notch_shell_bg(
        self,
        widget: Gtk.Widget,
        cr: cairo.Context,
        alpha: float = 0.0,
        morph_t: float = 1.0,
    ) -> None:
        alloc = widget.get_allocation()
        w = float(alloc.width)
        h = float(alloc.height)
        if w <= 4 or h <= 4:
            return
        t = max(0.0, min(1.0, morph_t))
        # Snappier horizontal spread + smooth vertical drop matching Dynamic Notch physics
        tw = 1.0 - (1.0 - t) ** 1.45
        th = t
        start_w = min(w, 148.0)
        start_h = min(h, 24.0)
        cur_w = start_w + (w - start_w) * tw
        cur_h = start_h + (h - start_h) * th
        cur_ear = 11.0 + (18.0 - 11.0) * t
        cur_br = 13.0 + (34.0 - 13.0) * t
        cur_x = (w - cur_w) / 2.0

        cr.save()
        cr.translate(cur_x, 0.0)
        notch_ear_path(cr, cur_w, cur_h, ear=cur_ear, br=cur_br)
        cr.set_source_rgb(*TOP_BAR_RGB)
        cr.fill()

        if alpha > 0.004 and t > 0.12:
            seed_txt = getattr(self, "_profile_login", "") or "student"
            paint_profile_mesh(
                cr,
                cur_w,
                cur_h,
                seed_txt,
                radius=cur_br,
                ear=cur_ear,
                top_flat=True,
                alpha=alpha * min(1.0, (t - 0.12) / 0.88),
                base_black=False,
            )
            fade_h = max(14.0, cur_h * 0.08)
            cr.save()
            notch_ear_path(cr, cur_w, cur_h, ear=cur_ear, br=cur_br)
            cr.clip()
            tr_r, tr_g, tr_b = TOP_BAR_RGB
            top_grad = cairo.LinearGradient(0.0, 0.0, 0.0, fade_h)
            top_grad.add_color_stop_rgba(0.0, tr_r, tr_g, tr_b, 1.0 * alpha)
            top_grad.add_color_stop_rgba(0.35, tr_r, tr_g, tr_b, 0.72 * alpha)
            top_grad.add_color_stop_rgba(0.68, tr_r, tr_g, tr_b, 0.28 * alpha)
            top_grad.add_color_stop_rgba(1.0, tr_r, tr_g, tr_b, 0.0)
            cr.set_source(top_grad)
            cr.rectangle(0.0, 0.0, cur_w, fade_h)
            cr.fill()
            cr.restore()

        if alpha > 0.04:
            cr.save()
            cr.set_line_width(1.0)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.14 * min(1.0, alpha))
            stroke_notch_ear_outline(cr, cur_w, cur_h, ear=cur_ear, br=cur_br)
            cr.restore()
        cr.restore()

    def _draw_intro_shell(self, widget: Gtk.Widget, cr: cairo.Context) -> bool:
        morph_t = getattr(self, "_morph_t", 1.0)
        self._paint_notch_shell_bg(widget, cr, alpha=0.0, morph_t=morph_t)
        return False

    def _draw_shell_surface(self, widget: Gtk.Widget, cr: cairo.Context) -> bool:
        alpha = getattr(self, "_profile_bg_alpha", 0.0)
        morph_t = getattr(self, "_morph_t", 1.0)
        self._paint_notch_shell_bg(widget, cr, alpha=alpha, morph_t=morph_t)
        return False

    def _build_profile_tab(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.get_style_context().add_class("notch-profile-mesh-card")

        self._pr_avatar = CircularAvatar(size=64)
        self._pr_avatar.set_halign(Gtk.Align.START)
        box.pack_start(self._pr_avatar, False, False, 0)

        name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        name_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self._pr_name = Gtk.Label(label="Student", xalign=0)
        self._pr_name.get_style_context().add_class("notch-profile-name")
        self._pr_handle = Gtk.Label(label="@login", xalign=0)
        self._pr_handle.get_style_context().add_class("notch-profile-sub")
        name_col.pack_start(self._pr_name, False, False, 0)
        name_col.pack_start(self._pr_handle, False, False, 0)

        acts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        acts.set_valign(Gtk.Align.CENTER)
        self._pr_link_btn = Gtk.Button(label="Connect")
        self._pr_link_btn.set_valign(Gtk.Align.CENTER)
        self._pr_link_btn.get_style_context().add_class("notch-outline-pill")
        self._pr_link_btn.connect("clicked", self._on_profile_pill_click)

        self._pr_bookmark_btn = Gtk.Button()
        self._pr_bookmark_btn.set_valign(Gtk.Align.CENTER)
        self._pr_bookmark_btn.get_style_context().add_class("notch-outline-circle")
        bm_icon = ProfileGlyph("bookmark", 15)
        bm_icon.set_halign(Gtk.Align.CENTER)
        bm_icon.set_valign(Gtk.Align.CENTER)
        self._pr_bookmark_btn.add(bm_icon)
        self._pr_bookmark_btn.set_tooltip_text("Sign in / Switch 42 Intra account")
        self._pr_bookmark_btn.connect("clicked", lambda *_: (self.hide_smooth(), self._on_open_login("intra")))

        acts.pack_start(self._pr_link_btn, False, False, 0)
        acts.pack_start(self._pr_bookmark_btn, False, False, 0)

        name_row.pack_start(name_col, True, True, 0)
        name_row.pack_end(acts, False, False, 0)
        box.pack_start(name_row, False, False, 0)

        # 3 borderless centered icon + value / label columns matching reference
        stats_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        stats_row.set_homogeneous(True)
        stats_row.set_margin_top(2)
        stats_row.set_margin_bottom(2)
        self._pr_lvl = self._profile_stat_col("star", "—", "Level")
        self._pr_cohort = self._profile_stat_col("card", "—", "Cohort · Promo")
        self._pr_campus = self._profile_stat_col("campus", "1337", "Campus")
        stats_row.pack_start(self._pr_lvl[0], True, True, 0)
        stats_row.pack_start(self._pr_cohort[0], True, True, 0)
        stats_row.pack_start(self._pr_campus[0], True, True, 0)
        box.pack_start(stats_row, False, False, 0)

        # Full-width crisp white CTA pill with black left arrow circle
        self._pr_cta_btn = Gtk.Button()
        self._pr_cta_btn.get_style_context().add_class("notch-white-cta")
        self._pr_cta_btn.connect("clicked", self._on_profile_cta_click)

        cta_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        circle = Gtk.Box()
        circle.get_style_context().add_class("notch-black-circle")
        circle.set_size_request(34, 34)
        circle.set_valign(Gtk.Align.CENTER)
        arrow = ProfileGlyph("arrow_right", 16)
        arrow.set_halign(Gtk.Align.CENTER)
        arrow.set_valign(Gtk.Align.CENTER)
        circle.pack_start(arrow, True, True, 0)

        self._pr_cta_lbl = Gtk.Label(label="Open 42 Intra", xalign=0.5)
        self._pr_cta_lbl.get_style_context().add_class("notch-white-cta-label")

        spacer = Gtk.Box()
        spacer.set_size_request(34, 34)
        spacer.set_valign(Gtk.Align.CENTER)

        cta_inner.pack_start(circle, False, False, 0)
        cta_inner.pack_start(self._pr_cta_lbl, True, True, 0)
        cta_inner.pack_end(spacer, False, False, 0)
        self._pr_cta_btn.add(cta_inner)
        box.pack_start(self._pr_cta_btn, False, False, 0)
        return box

    def _profile_stat_col(self, icon_kind: str, val: str, subtitle: str) -> tuple[Gtk.Box, Gtk.Label]:
        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        top.set_halign(Gtk.Align.START)
        icon = ProfileGlyph(icon_kind, 15)
        icon.set_valign(Gtk.Align.CENTER)
        v_lbl = Gtk.Label(label=val, xalign=0)
        v_lbl.get_style_context().add_class("notch-profile-stat")
        top.pack_start(icon, False, False, 0)
        top.pack_start(v_lbl, False, False, 0)

        sub = Gtk.Label(label=subtitle, xalign=0)
        sub.get_style_context().add_class("notch-profile-sub")
        col.pack_start(top, False, False, 0)
        col.pack_start(sub, False, False, 0)
        return col, v_lbl

    def _on_profile_pill_click(self, _btn: Gtk.Button) -> None:
        if getattr(self, "_intra_linked_flag", False) or getattr(self, "_simulate_mode", False):
            self._on_refresh()
        else:
            self.hide_smooth()
            self._on_open_login("intra")

    def _on_profile_cta_click(self, _btn: Gtk.Button) -> None:
        if getattr(self, "_intra_linked_flag", False) or getattr(self, "_simulate_mode", False):
            login = getattr(self, "_profile_login", "") or "me"
            try:
                Gio.AppInfo.launch_default_for_uri(f"https://profile.intra.42.fr/users/{login}", None)
            except GLib.Error:
                pass
            self.hide_smooth()
        else:
            self.hide_smooth()
            self._on_open_login("intra")

    def _on_header_chip_clicked(self, _btn: Gtk.Button) -> None:
        if getattr(self, "_simulate_mode", False) and self._on_exit_demo:
            self._on_exit_demo()
        else:
            self._switch_tab("stats")

    def _tick_profile_bg(self) -> bool:
        elapsed = time.monotonic() - self._bg_anim_start
        t = min(1.0, max(0.0, elapsed / 0.20))
        eased = 1.0 - (1.0 - t) ** 3
        self._profile_bg_alpha = self._bg_anim_from + (self._bg_anim_to - self._bg_anim_from) * eased
        self._e_shell.queue_draw()
        if t >= 1.0:
            self._profile_bg_alpha = self._bg_anim_to
            self._bg_anim_timer = 0
            return False
        return True

    def _animate_profile_bg(self, target_alpha: float, instant: bool = False) -> None:
        if instant or not self._animations_enabled():
            if self._bg_anim_timer:
                GLib.source_remove(self._bg_anim_timer)
                self._bg_anim_timer = 0
            self._profile_bg_alpha = target_alpha
            self._e_shell.queue_draw()
            return
        if abs(self._profile_bg_alpha - target_alpha) < 0.005:
            self._profile_bg_alpha = target_alpha
            return
        self._bg_anim_from = self._profile_bg_alpha
        self._bg_anim_to = target_alpha
        self._bg_anim_start = time.monotonic()
        if not self._bg_anim_timer:
            self._bg_anim_timer = GLib.timeout_add(16, self._tick_profile_bg)

    def _replay_tab_widgets(self, name: str) -> None:
        if not self._animations_enabled():
            return
        if name == "now":
            self._e_ring.replay(0.28)
            self._today_capsule.replay(0.28)
        elif name == "week":
            self._tick_ruler.replay(0.28)
            self._capsule_bar.replay(0.28)
        elif name == "stats":
            self._gauge.replay(0.30)

    def _switch_tab(self, name: str, instant: bool = False) -> None:
        self._active_tab = name
        first_visit = (not instant) and (name not in self._tab_seen)
        if first_visit:
            self._tab_seen.add(name)
        if instant or not self._animations_enabled():
            self._right_stack.set_transition_duration(0)
            self._right_stack.set_visible_child_name(name)
            self._right_stack.set_transition_duration(140 if self._animations_enabled() else 0)
        else:
            self._right_stack.set_transition_duration(180)
            self._right_stack.set_visible_child_name(name)
            if first_visit:
                self._replay_tab_widgets(name)

        shell_ctx = self._e_shell.get_style_context()
        if name == "profile":
            shell_ctx.add_class("profile-bg")
            self._animate_profile_bg(1.0, instant=instant)
        else:
            shell_ctx.remove_class("profile-bg")
            self._animate_profile_bg(0.0, instant=instant)

        for btn, key in (
            (self._tab_now, "now"),
            (self._tab_week, "week"),
            (self._tab_stats, "stats"),
            (self._tab_sess, "sessions"),
            (self._tab_prof, "profile"),
        ):
            ctx = btn.get_style_context()
            ctx.remove_class("active")
            if key == name:
                ctx.add_class("active")
        self._sync_period_chip()
        self._e_shell.queue_draw()

    def _sync_period_chip(self) -> None:
        p_pct = getattr(self, "_period_pct", 0)
        sim = getattr(self, "_simulate_mode", False)
        locked = getattr(self, "_is_locked", False)
        active = getattr(self, "_active_tab", "now")
        ctx = self._e_period_chip.get_style_context()
        ctx.remove_class("notch-demo-pill")
        ctx.remove_class("notch-locked-pill")
        if sim:
            ctx.add_class("notch-demo-pill")
            self._e_period_chip.set_label("Demo · Go Live")
            self._e_period_chip.show()
        elif locked:
            ctx.add_class("notch-locked-pill")
            self._e_period_chip.set_label("Paused · Locked")
            self._e_period_chip.show()
        else:
            self._e_period_chip.set_label(f"Period · {p_pct}%")
            self._e_period_chip.show()

    def show_mode(self, mode: str = "expanded", instant: bool = False) -> None:
        if self._open_delay_id:
            GLib.source_remove(self._open_delay_id)
            self._open_delay_id = 0
        if getattr(self, "_close_fallback_id", 0):
            GLib.source_remove(self._close_fallback_id)
            self._close_fallback_id = 0
        self._closing = False
        self._mode = "expanded"
        self._last_shown_mono = time.monotonic()
        self._notify_visibility(True)
        self._start_pointer_guard()
        play_brand_intro = (not instant) and self._animations_enabled() and (not self._intro_played)
        if not play_brand_intro:
            self._root_stack.set_visible_child_name("expanded")
        display = Gdk.Display.get_default()
        if display is None:
            return
        mon = display.get_primary_monitor() or (display.get_monitor(0) if display.get_n_monitors() > 0 else None)
        if mon is None:
            return
        geom = mon.get_geometry()
        work = mon.get_workarea()

        _, nat_w = self._root_stack.get_preferred_width()
        w = max(self._last_window_w or 456, nat_w)
        x = geom.x + (geom.width - w) // 2
        y = max(geom.y, work.y)

        if instant or not self._animations_enabled():
            self._start_morph(1.0, 0.0, instant=True)
            self.show_all()
            self._sync_period_chip()
            self.move(x, y)
            self._present_now()
            return

        was_visible = self.get_visible()
        if not was_visible:
            self._tab_seen.clear()
            self._morph_t = 0.0
        self._apply_morph_visuals()
        self.show_all()
        if not play_brand_intro:
            self._root_stack.set_transition_duration(0)
            self._root_stack.set_visible_child_name("expanded")
            self._root_stack.set_transition_duration(220 if self._animations_enabled() else 0)
        self._sync_period_chip()
        self.move(x, y)
        self._present_now()
        if was_visible:
            self._start_morph(1.0, 0.18, instant=False)
        else:
            if play_brand_intro:
                self._start_intro()
            self._tab_seen.add(self._active_tab)
            self._start_morph(1.0, 0.24, instant=False)
            if not play_brand_intro:
                self._replay_tab_widgets(self._active_tab)

    def update_state(self, state: DashboardState, config: AppConfig) -> None:
        lang = config.language
        self._e_shell.set_direction(Gtk.TextDirection.RTL if is_rtl(lang) else Gtk.TextDirection.LTR)
        pct = int(round(min(1.0, state.daily_progress) * 100)) if not state.is_off_day else (100 if state.today_net_sec > 0 else 0)
        p_pct = int(round(state.period_progress * 100))
        status_txt = tr(
            lang,
            {
                "active": "on_track",
                "locked": "locked",
                "done": "goal_done",
                "off_day": "off_day",
                "offline": "offline",
            }.get(state.status, "on_track"),
        )
        if state.is_off_day:
            if state.is_locked:
                status_txt = f"{status_txt} · Paused"
                dot_hex = "#F5B041"
            elif state.active_work_live:
                status_txt = f"{status_txt} · Logging"
                dot_hex = "#34D399"
            elif state.today_net_sec > 0:
                status_txt = f"{status_txt} · +{format_hm_compact(state.today_net_sec)}"
                dot_hex = "#F5B041"
            else:
                dot_hex = "#94A3B8"
        else:
            dot_hex = (
                "#F5B041"
                if state.status == "locked"
                else ("#34D399" if state.status in ("active", "done") else "#94A3B8")
            )

        eta_part = (
            "Paused · Unlock to resume"
            if state.is_locked
            else ("Off Day · Rest day" if state.is_off_day else (f"ends {state.eta_clock}" if state.eta_clock else status_txt))
        )

        # Hero Today tab & header chip
        self._period_pct = p_pct
        self._simulate_mode = config.simulate_mode
        self._is_locked = state.is_locked
        self._e_ring.set_data(state.daily_progress, state.status, f"{pct}%")
        self._e_kicker.set_markup(
            f"{status_txt} <span foreground='{dot_hex}'>●</span>{(' · ends ' + state.eta_clock) if (state.eta_clock and not state.is_locked and not state.is_off_day) else ''}"
        )
        self._e_clock.set_text(format_hms(state.today_net_sec))
        if state.is_locked:
            bar_right = "Off Day · Paused" if state.is_off_day else "Paused"
        elif state.is_off_day:
            bar_right = (
                f"Off Day · +{format_hm_compact(state.today_net_sec)}"
                if state.today_net_sec > 0
                else "Off Day"
            )
        elif state.overtime_hours > 0.01:
            bar_right = f"30h+ · +{format_hours_hm(state.overtime_hours)}"
        elif state.daily_reached:
            bar_right = "Goal Reached"
        else:
            bar_right = f"{format_hm_compact(state.daily_remaining_sec)} left"
        self._today_capsule.set_data(state.daily_progress, "Today", bar_right)
        if state.is_locked:
            self._e_credit_line.set_markup("<span foreground='#F5B041'>● Paused</span>")
        elif state.attendo_linked and (state.attendo_recorded_today_sec > 0 or state.attendo_additional_today_sec > 0):
            rec_txt = format_hm_compact(state.attendo_recorded_today_sec)
            if state.attendo_additional_today_sec > 0:
                self._e_credit_line.set_text(
                    f"Recorded {rec_txt} · +{format_hm_compact(state.attendo_additional_today_sec)} live"
                )
            else:
                self._e_credit_line.set_text(f"Recorded {rec_txt}")
        elif state.is_off_day and state.today_net_sec == 0:
            self._e_credit_line.set_text("Off Day")
        elif state.today_locked_sec > 0:
            self._e_credit_line.set_text(f"Locked {format_hm_compact(state.today_locked_sec)}")
        elif state.current_session_net_sec > 0:
            self._e_credit_line.set_text(f"Session {format_hm_compact(state.current_session_net_sec)}")
        else:
            self._e_credit_line.set_text("Ready")
        self._sync_period_chip()

        off_ctx = self._e_off_btn.get_style_context()
        if state.is_off_day:
            off_ctx.add_class("notch-off-active")
            self._e_off_btn.set_label("✓ Off Day")
        else:
            off_ctx.remove_class("notch-off-active")
            self._e_off_btn.set_label("Off Day")

        # Week Tab (Today Pace Goal + Tick-Ruler + Period Capsule Bar + Interactive Week)
        if state.overtime_hours > 0.01:
            self._rn_meta.set_text(f"{state.period_target_hours:.0f}h+ · +{format_hours_hm(state.overtime_hours)}")
            ruler_target_h = max(1.0, state.today_net_sec / 3600.0)
        elif state.is_off_day:
            self._rn_meta.set_text(
                f"Off Day · +{format_hm_compact(state.today_net_sec)}"
                if state.today_net_sec > 0
                else "Off Day"
            )
            ruler_target_h = max(1.0, state.today_net_sec / 3600.0)
        else:
            self._rn_meta.set_text(f"Goal: {format_hm_compact(state.daily_required_sec)}")
            ruler_target_h = max(1.0, state.daily_required_sec / 3600.0)
        self._tick_ruler.set_data(state.daily_progress, state.status, ruler_target_h)
        self._capsule_bar.set_data(
            state.period_progress,
            "Period",
            f"{p_pct}% · {format_hours_hm(state.period_net_hours)} / {state.period_target_hours:.0f}h",
        )
        self._week_strip.set_days(state.day_nodes)

        # Separate portal chips with status indicator
        intra_dot = "#34D399" if state.intra_linked else "#F5B041"
        intra_val = (
            format_hm_compact(state.intra_today_sec)
            if (state.intra_linked and state.intra_today_sec is not None)
            else "Link"
        )
        self._intra_chip.get_child().set_markup(
            f"<span foreground='{intra_dot}'>●</span> 42 Intra · {intra_val}"
        )

        att_dot = "#34D399" if state.attendo_linked else "#F5B041"
        if state.attendo_linked and state.attendo_period_hours is not None:
            att_val = (
                format_hours_hm(state.attendo_period_hours)
                if state.attendo_period_active
                else f"Last {format_hours_hm(state.attendo_period_hours)}"
            )
        else:
            att_val = "Link"
        self._attendo_chip.get_child().set_markup(
            f"<span foreground='{att_dot}'>●</span> Attendo · {att_val}"
        )

        # Right Stats
        wd_note = f" · {state.active_workdays_left} workdays left" if state.active_workdays_left > 0 else ""
        self._st_period.set_text(
            f"Attendo Period · {state.period_start_iso[5:]} → {state.period_end_iso[5:]}{wd_note}"
        )
        self._gauge.set_data(state.period_progress, state.daily_progress, f"{p_pct}%")
        self._st_legend.set_markup(
            f"<span foreground='#F5B041'>●</span> Period {p_pct}%  ·  <span foreground='#E05CE0'>●</span> Today {pct}%"
        )
        self._st_net[1].set_text(format_hours_hm(state.period_net_hours))
        if state.overtime_hours > 0.01:
            pace_txt = f"+{format_hours_hm(state.overtime_hours)} extra"
        elif state.period_remaining_hours > 0.01:
            pace_txt = f"{format_hm_compact(state.daily_pace_sec)}/d"
        else:
            pace_txt = "Target Met"
        self._st_cred[1].set_text(pace_txt)
        self._st_rem[1].set_text(
            "Met ✓" if state.period_remaining_hours <= 0.01 else format_hours_hm(state.period_remaining_hours)
        )

        # Right Sessions (only rebuild widgets when displayed data changes to avoid 1Hz lag)
        self._rs_summary.set_text(
            f"Week {format_hm_compact(state.week_net_sec)} · Month {format_hm_compact(state.month_net_sec)}"
        )
        sess_rows_data = [
            (
                sess.session_id,
                sess.host.split(".")[0] if sess.host else "campus",
                sess.is_live,
                casablanca_now(sess.start_ts).strftime("%a %d %b · %H:%M"),
                format_hm_compact(compute_session_net_seconds(sess, state.now_ts)),
            )
            for sess in state.recent_sessions[:4]
        ]
        sess_sig = (tuple(sess_rows_data), state.location or "Offline")
        if sess_sig != self._last_sessions_sig:
            self._last_sessions_sig = sess_sig
            for child in self._sess_list.get_children():
                self._sess_list.remove(child)
            ring_colors = [
                (0.45, 0.50, 0.98, 0.95),
                (0.96, 0.69, 0.25, 0.95),
                (0.92, 0.36, 0.44, 0.95),
                (0.31, 0.70, 1.00, 0.95),
            ]
            if not sess_rows_data:
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                row.get_style_context().add_class("notch-row-item")
                bullet = ColorRingBullet((1.0, 1.0, 1.0, 0.30))
                bullet.set_valign(Gtk.Align.CENTER)
                lbl = Gtk.Label(label="No active session", xalign=0)
                lbl.get_style_context().add_class("kit-row-title")
                tm = Gtk.Label(label=state.location or "Offline", xalign=1)
                tm.get_style_context().add_class("notch-mono-sub")
                row.pack_start(bullet, False, False, 0)
                row.pack_start(lbl, True, True, 0)
                row.pack_end(tm, False, False, 0)
                self._sess_list.pack_start(row, False, False, 0)
            for idx, (_sid, host_short, is_live, date_lbl, net_txt) in enumerate(sess_rows_data):
                row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                row.get_style_context().add_class("notch-row-item")
                bullet = ColorRingBullet(ring_colors[idx % len(ring_colors)])
                bullet.set_valign(Gtk.Align.CENTER)
                lbl = Gtk.Label(
                    label=f"{date_lbl} · {host_short}{' · Live' if is_live else ''}",
                    xalign=0,
                )
                lbl.get_style_context().add_class("kit-row-title")
                tm = Gtk.Label(label=net_txt, xalign=1)
                tm.get_style_context().add_class("notch-mono-sub")
                row.pack_start(bullet, False, False, 0)
                row.pack_start(lbl, True, True, 0)
                row.pack_end(tm, False, False, 0)
                self._sess_list.pack_start(row, False, False, 0)
            self._sess_list.show_all()

        # Profile Tab (skip redundant redraws when profile fields are unchanged)
        self._intra_linked_flag = state.intra_linked
        self._profile_login = state.username
        disp_name = state.display_name or state.username
        camp_raw = (state.campus or "1337").strip()
        camp_txt = camp_raw[5:].strip() if camp_raw.startswith("1337 ") else camp_raw
        prof_sig = (
            state.avatar_path,
            disp_name,
            state.username,
            state.location,
            state.is_locked,
            state.intra_linked,
            config.simulate_mode,
            state.level,
            state.cohort,
            camp_txt,
        )
        if prof_sig != self._last_profile_sig:
            self._last_profile_sig = prof_sig
            self._pr_avatar.set_profile(state.avatar_path, disp_name, state.username)
            self._pr_name.set_text(disp_name)
            if state.location:
                if state.is_locked:
                    loc_markup = f"@{GLib.markup_escape_text(state.username)} · <span foreground='#F5B041'>● Paused · {GLib.markup_escape_text(state.location)}</span>"
                else:
                    loc_markup = f"@{GLib.markup_escape_text(state.username)} · <span foreground='#4ADE80'>● {GLib.markup_escape_text(state.location)}</span>"
            else:
                loc_markup = f"@{GLib.markup_escape_text(state.username)} · ○ No active session"
            self._pr_handle.set_markup(loc_markup)
            self._pr_link_btn.set_label("↻ Sync" if (state.intra_linked or config.simulate_mode) else "Connect")
            self._pr_lvl[1].set_text(f"{state.level:.2f}" if state.level is not None else "—")
            self._pr_cohort[1].set_text(state.cohort or "—")
            self._pr_campus[1].set_text(camp_txt or "1337")
            self._pr_cta_lbl.set_text(
                "Open 42 Intra" if (state.intra_linked or config.simulate_mode) else "Sign in with 42 Intra"
            )
            if getattr(self, "_active_tab", "now") == "profile":
                self._e_shell.queue_draw()
