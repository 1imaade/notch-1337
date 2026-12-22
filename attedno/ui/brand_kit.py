"""Brand-kit UI theme & custom Cairo primitives modeled on the user's 8 reference screens."""

from __future__ import annotations

import math
import time
from datetime import date
from pathlib import Path
from typing import Sequence

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GdkPixbuf", "2.0")
from gi.repository import Gdk, GdkPixbuf, GLib, Gtk

from ..models import DayNodeState

BRAND_PALETTE = {
    "coral": (1.0, 107 / 255, 53 / 255),       # #FF6B35 (Tick ruler & elevated today dot)
    "amber": (245 / 255, 176 / 255, 65 / 255), # #F5B041 (Outer gauge arc & focus icon)
    "magenta": (224 / 255, 92 / 255, 224 / 255), # #E05CE0 (Inner gauge arc & break badge)
    "mint": (52 / 255, 211 / 255, 153 / 255),  # #34D399 (Live active dot)
    "sky": (79 / 255, 179 / 255, 255 / 255),   # #4FB3FF (Portal / link accent)
}

TOP_BAR_RGB = (19 / 255.0, 19 / 255.0, 19 / 255.0)  # #131313 GNOME Shell top bar

BRAND_CSS = """
window, .glass-window {
    background-color: transparent;
}

/* Smoked obsidian + subtle warm ambient copper/slate wash like reference images 1, 4, 5 */
.kit-shell {
    background-color: rgba(16, 15, 18, 0.96);
    background-image: linear-gradient(
        145deg,
        rgba(56, 74, 92, 0.34) 0%,
        rgba(24, 21, 20, 0.94) 42%,
        rgba(84, 42, 18, 0.42) 100%
    );
    border-radius: 26px;
    border: 1px solid rgba(255, 255, 255, 0.14);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.16), 0 22px 50px rgba(0, 0, 0, 0.72);
    padding: 16px 18px 16px 18px;
    color: #FFFFFF;
    font-family: "SF Pro Display", "Inter", "Cantarell", "Noto Sans", sans-serif;
}

.kit-seg-pill {
    background-color: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 999px;
    padding: 3px;
}

.kit-seg-btn {
    background-color: transparent;
    background-image: none;
    border: none;
    box-shadow: none;
    border-radius: 999px;
    padding: 4px 14px;
    font-size: 11.5px;
    font-weight: 600;
    color: rgba(255, 255, 255, 0.60);
    transition: background-color 140ms ease, color 140ms ease;
}

.kit-seg-btn:hover {
    color: #FFFFFF;
}

.kit-seg-btn.active {
    background-color: rgba(255, 255, 255, 0.16);
    color: #FFFFFF;
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.18);
}

.kit-circle-btn {
    background-color: rgba(255, 255, 255, 0.07);
    border: 1px solid rgba(255, 255, 255, 0.10);
    border-radius: 999px;
    min-width: 30px;
    min-height: 30px;
    padding: 0;
    color: #FFFFFF;
}

.kit-circle-btn:hover {
    background-color: rgba(255, 255, 255, 0.15);
}

.kit-white-circle-btn {
    background-color: #FFFFFF;
    border: none;
    border-radius: 999px;
    min-width: 30px;
    min-height: 30px;
    padding: 0;
    color: #111111;
}

.kit-white-circle-btn:hover {
    background-color: rgba(255, 255, 255, 0.88);
}

.kit-kicker {
    font-size: 12px;
    font-weight: 500;
    color: rgba(255, 255, 255, 0.68);
}

.kit-hero-clock {
    font-family: "SF Mono", "JetBrains Mono", "Noto Mono", monospace;
    font-size: 36px;
    font-weight: 700;
    color: #FFFFFF;
    letter-spacing: -0.6px;
}

.kit-pill-primary {
    background-color: rgba(255, 255, 255, 0.18);
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 999px;
    padding: 5px 14px;
    font-size: 11.5px;
    font-weight: 600;
    color: #FFFFFF;
}

.kit-pill-primary:hover {
    background-color: rgba(255, 255, 255, 0.26);
}

.kit-pill-ghost {
    background-color: rgba(255, 255, 255, 0.05);
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 999px;
    padding: 5px 12px;
    font-size: 11.5px;
    font-weight: 600;
    color: rgba(255, 255, 255, 0.86);
}

.kit-pill-ghost:hover {
    background-color: rgba(255, 255, 255, 0.12);
    color: #FFFFFF;
}

.kit-list-row {
    background-color: rgba(255, 255, 255, 0.075);
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 16px;
    padding: 9px 12px;
    transition: background-color 140ms ease;
}

.kit-list-row:hover {
    background-color: rgba(255, 255, 255, 0.115);
}

.kit-row-title {
    font-size: 12.5px;
    font-weight: 600;
    color: #FFFFFF;
}

.kit-row-val {
    font-family: "SF Mono", "JetBrains Mono", "Noto Mono", monospace;
    font-size: 12.5px;
    font-weight: 700;
    color: #FFFFFF;
}

.kit-row-sub {
    font-size: 11px;
    color: rgba(255, 255, 255, 0.56);
}

.kit-badge-amber {
    background-color: rgba(245, 176, 65, 0.25);
    border: 1px solid rgba(245, 176, 65, 0.45);
    border-radius: 999px;
    min-width: 28px;
    min-height: 28px;
}

.kit-badge-magenta {
    background-color: rgba(224, 92, 224, 0.24);
    border: 1px solid rgba(224, 92, 224, 0.44);
    border-radius: 999px;
    min-width: 28px;
    min-height: 28px;
}

.kit-badge-sky {
    background-color: rgba(79, 179, 255, 0.22);
    border: 1px solid rgba(79, 179, 255, 0.42);
    border-radius: 999px;
    min-width: 28px;
    min-height: 28px;
}

.kit-stat-card {
    background-color: rgba(255, 255, 255, 0.075);
    background-image: linear-gradient(
        160deg,
        rgba(255, 255, 255, 0.06) 0%,
        rgba(255, 255, 255, 0.01) 100%
    );
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: 20px;
    padding: 12px 13px;
}

.kit-stat-label {
    font-size: 11.5px;
    font-weight: 500;
    color: rgba(255, 255, 255, 0.80);
}

.kit-stat-big {
    font-size: 22px;
    font-weight: 600;
    color: #FFFFFF;
}

.kit-stat-unit {
    font-size: 12px;
    font-weight: 500;
    color: rgba(255, 255, 255, 0.65);
}

.kit-period-chip {
    background-color: rgba(255, 255, 255, 0.06);
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: 999px;
    padding: 4px 14px;
    font-size: 11.5px;
    font-weight: 600;
    color: #FFFFFF;
}

.kit-gauge-msg {
    font-size: 11.5px;
    color: rgba(255, 255, 255, 0.72);
}

.prefs-shell {
    background-color: #07080B;
    color: #FFFFFF;
    font-family: "SF Pro Display", "Inter", "Cantarell", "Noto Sans", sans-serif;
}

.prefs-shell.about-bg {
    background-color: transparent;
    background-image: none;
}

.prefs-shell.about-bg .kit-seg-pill {
    background-color: rgba(0, 0, 0, 0.24);
    border-color: rgba(255, 255, 255, 0.22);
}

.prefs-shell.about-bg .kit-seg-btn {
    color: rgba(255, 255, 255, 0.78);
}

.prefs-shell.about-bg .kit-seg-btn:hover {
    color: #FFFFFF;
}

.prefs-shell.about-bg .kit-seg-btn.active {
    background-color: rgba(255, 255, 255, 0.22);
    color: #FFFFFF;
}

.prefs-shell.about-bg .min-chip-btn {
    background-color: rgba(255, 255, 255, 0.12);
    border-color: rgba(255, 255, 255, 0.34);
}

.prefs-shell combobox button,
.prefs-shell combobox button.combo {
    background-color: rgba(255, 255, 255, 0.08);
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 10px;
    padding: 5px 12px;
    color: #FFFFFF;
    box-shadow: none;
    min-height: 30px;
}

.prefs-shell combobox button:hover {
    background-color: rgba(255, 255, 255, 0.14);
    border-color: rgba(255, 255, 255, 0.24);
}

.prefs-shell combobox arrow {
    color: rgba(255, 255, 255, 0.78);
    -gtk-icon-source: -gtk-icontheme("pan-down-symbolic");
    min-width: 14px;
    min-height: 14px;
    background-color: transparent;
    border: none;
}

.prefs-shell menu {
    background-color: #11131A;
    color: #FFFFFF;
    border: 1px solid rgba(255, 255, 255, 0.14);
    border-radius: 12px;
    padding: 4px;
}

.prefs-shell menu menuitem {
    color: #FFFFFF;
    border-radius: 8px;
    padding: 6px 10px;
}

.prefs-shell menu menuitem:hover {
    background-color: rgba(255, 107, 53, 0.22);
}

.prefs-shell entry {
    background-color: rgba(255, 255, 255, 0.07);
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.13);
    border-radius: 10px;
    padding: 6px 10px;
    color: #FFFFFF;
    caret-color: #FFFFFF;
    box-shadow: none;
}

.prefs-shell entry placeholder {
    color: rgba(255, 255, 255, 0.36);
}

.prefs-shell entry:focus {
    border-color: rgba(255, 107, 53, 0.72);
}

.prefs-shell spinbutton {
    background-color: rgba(255, 255, 255, 0.07);
    border: 1px solid rgba(255, 255, 255, 0.13);
    border-radius: 10px;
    color: #FFFFFF;
    box-shadow: none;
}

.prefs-shell spinbutton entry {
    background-color: transparent;
    border: none;
    padding: 4px 8px;
}

.prefs-shell spinbutton button {
    background-color: rgba(255, 255, 255, 0.06);
    background-image: none;
    border: none;
    border-left: 1px solid rgba(255, 255, 255, 0.10);
    color: #FFFFFF;
    box-shadow: none;
    min-width: 28px;
}

.prefs-shell spinbutton button:hover {
    background-color: rgba(255, 255, 255, 0.14);
}

.prefs-shell switch {
    background-color: rgba(255, 255, 255, 0.14);
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 999px;
    color: transparent;
    box-shadow: none;
}

.prefs-shell switch:checked {
    background-color: #FF6B35;
    border-color: #FF6B35;
}

.prefs-shell switch slider {
    background-color: #FFFFFF;
    border-radius: 999px;
    margin: 2px;
    min-width: 18px;
    min-height: 18px;
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.35);
}

.prefs-shell checkbutton {
    color: rgba(255, 255, 255, 0.85);
}

.prefs-shell checkbutton check {
    background-color: rgba(255, 255, 255, 0.07);
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.20);
    border-radius: 6px;
}

.prefs-shell checkbutton check:checked {
    background-color: #FF6B35;
    border-color: #FF6B35;
    color: #FFFFFF;
}

.prefs-card {
    background-color: rgba(255, 255, 255, 0.045);
    border-radius: 16px;
    border: 1px solid rgba(255, 255, 255, 0.09);
    padding: 14px 16px;
}

.prefs-btn {
    background-color: #FF6B35;
    border: none;
    border-radius: 999px;
    padding: 6px 16px;
    font-size: 12px;
    font-weight: 700;
    color: #FFFFFF;
}

.prefs-btn:hover {
    background-color: #FF7F50;
}

.prefs-status-pill {
    background-color: rgba(255, 255, 255, 0.07);
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 999px;
    padding: 4px 12px;
    font-size: 11px;
    font-weight: 600;
    color: rgba(255, 255, 255, 0.90);
}

.min-chip-btn {
    background-color: rgba(255, 255, 255, 0.08);
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: 999px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 600;
    color: #FFFFFF;
}

.min-chip-btn:hover {
    background-color: rgba(255, 255, 255, 0.15);
}

.prefs-about-card {
    background-color: transparent;
    border: none;
    padding: 8px 4px 4px 4px;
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

.kit-muted {
    font-size: 11.5px;
    color: rgba(255, 255, 255, 0.56);
}

.onb-title {
    font-size: 19px;
    font-weight: 700;
    color: #FFFFFF;
    letter-spacing: -0.3px;
}

.onb-subtitle {
    font-size: 12px;
    color: rgba(255, 255, 255, 0.64);
}

.onb-dot {
    background-color: rgba(255, 255, 255, 0.16);
    border-radius: 999px;
    min-width: 7px;
    min-height: 7px;
}

.onb-dot.active {
    background-color: #FF6B35;
    min-width: 18px;
}

.onb-keycap {
    background-color: rgba(255, 255, 255, 0.10);
    border: 1px solid rgba(255, 255, 255, 0.24);
    border-bottom-width: 3px;
    border-radius: 10px;
    padding: 7px 16px;
    font-family: "SF Mono", "JetBrains Mono", monospace;
    font-size: 13px;
    font-weight: 700;
    color: #FFFFFF;
}

.onb-choice {
    background-color: rgba(255, 255, 255, 0.06);
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 999px;
    padding: 5px 12px;
    font-size: 11.5px;
    font-weight: 600;
    color: rgba(255, 255, 255, 0.78);
    box-shadow: none;
    transition: background-color 140ms ease, border-color 140ms ease;
}

.onb-choice:hover {
    background-color: rgba(255, 255, 255, 0.13);
    color: #FFFFFF;
}

.onb-choice.active {
    background-color: rgba(255, 107, 53, 0.22);
    border-color: #FF6B35;
    color: #FFFFFF;
}

.onb-feature-row {
    background-color: rgba(255, 255, 255, 0.045);
    border: 1px solid rgba(255, 255, 255, 0.085);
    border-radius: 14px;
    padding: 9px 12px;
}
"""

_INSTALLED = False


def install_brand_css() -> None:
    global _INSTALLED
    if _INSTALLED:
        return
    screen = Gdk.Screen.get_default()
    if screen is None:
        return
    provider = Gtk.CssProvider()
    provider.load_from_data(BRAND_CSS.encode("utf-8"))
    Gtk.StyleContext.add_provider_for_screen(
        screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
    )
    _INSTALLED = True


def status_rgb(status: str) -> tuple[float, float, float]:
    if status == "locked":
        return BRAND_PALETTE["amber"]
    if status == "done":
        return BRAND_PALETTE["mint"]
    if status == "off_day":
        return (163 / 255, 230 / 255, 53 / 255)
    return BRAND_PALETTE["coral"]


def rounded_rect(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    r = min(r, w / 2.0, h / 2.0)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2.0, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2.0)
    cr.arc(x + r, y + h - r, r, math.pi / 2.0, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 1.5 * math.pi)
    cr.close_path()


def draw_1337_logo(cr: cairo.Context, x: float, y: float, h: float = 23.0, alpha: float = 1.0) -> float:
    """Draw geometric chamfered 1337 numerals and return total rendered width."""
    sc = h / 26.0
    t = 5.0 * sc
    c = 3.8 * sc
    gap = 4.6 * sc
    cr.save()
    cr.set_source_rgba(1.0, 1.0, 1.0, alpha)

    def _draw_3(ox: float, w: float) -> None:
        hh = 26.0 * sc
        cr.new_path()
        cr.move_to(ox, y)
        cr.line_to(ox + w - c, y)
        cr.line_to(ox + w, y + c)
        cr.line_to(ox + w, y + hh / 2.0 - 2.0 * sc)
        cr.line_to(ox + w - 2.6 * sc, y + hh / 2.0)
        cr.line_to(ox + w, y + hh / 2.0 + 2.0 * sc)
        cr.line_to(ox + w, y + hh - c)
        cr.line_to(ox + w - c, y + hh)
        cr.line_to(ox, y + hh)
        cr.line_to(ox, y + hh - t)
        cr.line_to(ox + w - t, y + hh - t)
        cr.line_to(ox + w - t, y + hh / 2.0 + t / 2.0)
        cr.line_to(ox + 5.4 * sc, y + hh / 2.0 + t / 2.0)
        cr.line_to(ox + 5.4 * sc, y + hh / 2.0 - t / 2.0)
        cr.line_to(ox + w - t, y + hh / 2.0 - t / 2.0)
        cr.line_to(ox + w - t, y + t)
        cr.line_to(ox, y + t)
        cr.close_path()
        cr.fill()

    w1 = 12.2 * sc
    hh = 26.0 * sc
    cr.new_path()
    cr.move_to(x, y + 5.2 * sc)
    cr.line_to(x + 5.6 * sc, y)
    cr.line_to(x + w1, y)
    cr.line_to(x + w1, y + hh)
    cr.line_to(x + w1 - t, y + hh)
    cr.line_to(x + w1 - t, y + 5.5 * sc)
    cr.line_to(x + 2.2 * sc, y + 8.0 * sc)
    cr.close_path()
    cr.fill()

    x2 = x + w1 + gap
    w3 = 17.5 * sc
    _draw_3(x2, w3)

    x3 = x2 + w3 + gap
    _draw_3(x3, w3)

    x4 = x3 + w3 + gap
    w7 = 18.0 * sc
    cr.new_path()
    cr.move_to(x4, y)
    cr.line_to(x4 + w7, y)
    cr.line_to(x4 + w7, y + t)
    cr.line_to(x4 + 8.6 * sc, y + hh)
    cr.line_to(x4 + 3.0 * sc, y + hh)
    cr.line_to(x4 + 12.0 * sc, y + t)
    cr.line_to(x4, y + t)
    cr.close_path()
    cr.fill()

    cr.restore()
    return (x4 + w7) - x


class TickRulerMeter(Gtk.DrawingArea):
    """Image 3 inspired vertical pill tick-ruler with glowing coral progress & edge fade."""

    def __init__(self, tick_count: int = 28) -> None:
        super().__init__()
        self._tick_count = tick_count
        self._progress = 0.0
        self._target_progress = 0.0
        self._anim_from = 0.0
        self._anim_start = 0.0
        self._anim_dur = 0.24
        self._anim_timer = 0
        self._initialized = False
        self._status = "active"
        self._target_hours = 6.0
        self.set_size_request(280, 38)
        self.connect("draw", self._on_draw)
        self.connect("destroy", lambda *_: self._stop_anim())

    def _stop_anim(self) -> None:
        if self._anim_timer:
            GLib.source_remove(self._anim_timer)
            self._anim_timer = 0

    def _tick_anim(self) -> bool:
        elapsed = time.monotonic() - self._anim_start
        t = min(1.0, max(0.0, elapsed / max(0.05, self._anim_dur)))
        eased = 1.0 - (1.0 - t) ** 3
        self._progress = self._anim_from + (self._target_progress - self._anim_from) * eased
        self.queue_draw()
        if t >= 1.0:
            self._progress = self._target_progress
            self._anim_timer = 0
            return False
        return True

    def set_data(self, progress: float, status: str, target_hours: float) -> None:
        target = max(0.0, min(1.0, progress))
        self._status = status
        self._target_hours = max(1.0, target_hours)
        if not self._initialized or abs(target - self._progress) <= 0.002:
            self._stop_anim()
            self._progress = target
            self._target_progress = target
            self._initialized = True
            self.queue_draw()
            return
        self._target_progress = target
        self._anim_from = self._progress
        self._anim_dur = 0.22
        self._anim_start = time.monotonic()
        if not self._anim_timer:
            self._anim_timer = GLib.timeout_add(16, self._tick_anim)

    def replay(self, duration: float = 0.26) -> None:
        if self._target_progress <= 0.01:
            return
        self._stop_anim()
        self._progress = 0.0
        self._anim_from = 0.0
        self._anim_dur = max(0.12, duration)
        self._anim_start = time.monotonic()
        self._anim_timer = GLib.timeout_add(16, self._tick_anim)
        self.queue_draw()

    def _on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        w = max(120.0, float(alloc.width))
        n = self._tick_count
        tick_w = 5.0
        gap = (w - n * tick_w) / max(1, n - 1)
        tick_y = 14.0
        tick_h = 20.0
        lit = int(round(self._progress * n))
        r, g, b = status_rgb(self._status)

        # Top ruler numbers (0, mid, target)
        cr.select_font_face("JetBrains Mono", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(9.5)
        mid_idx = n // 2
        end_idx = n - 2
        marks = [(1, "0h"), (mid_idx, f"{self._target_hours / 2:.1f}h"), (end_idx, f"{self._target_hours:.1f}h")]
        for idx, label in marks:
            cx = idx * (tick_w + gap) + tick_w / 2.0
            ext = cr.text_extents(label)
            is_lit = idx < lit
            cr.set_source_rgba(r, g, b, 0.92) if is_lit else cr.set_source_rgba(1, 1, 1, 0.40)
            cr.move_to(max(0.0, min(w - ext.width, cx - ext.width / 2.0 - ext.x_bearing)), 9.5)
            cr.show_text(label)

        for i in range(n):
            x = i * (tick_w + gap)
            # Subtle edge fade like Image 3
            edge_dist = min(i, n - 1 - i)
            edge_alpha = 0.35 if edge_dist == 0 else (0.68 if edge_dist == 1 else 1.0)
            rounded_rect(cr, x, tick_y, tick_w, tick_h, tick_w / 2.0)
            if i < lit:
                cr.set_source_rgba(r, g, b, 0.96 * edge_alpha)
            else:
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.17 * edge_alpha)
            cr.fill()
        return False


class CapsuleFillBar(Gtk.DrawingArea):
    """Image 2 inspired tactile rounded capsule fill bar with vertical hairline thumb."""

    def __init__(self, height: int = 40) -> None:
        super().__init__()
        self._progress = 0.0
        self._target_progress = 0.0
        self._anim_from = 0.0
        self._anim_start = 0.0
        self._anim_timer = 0
        self._initialized = False
        self._left_label = "Today Goal"
        self._right_label = "0%"
        self.set_size_request(280, height)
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

    def set_data(self, progress: float, left_label: str, right_label: str) -> None:
        target = max(0.0, min(1.0, progress))
        self._left_label = left_label
        self._right_label = right_label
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
        w = max(120.0, float(alloc.width))
        h = float(alloc.height)
        rad = 15.0

        # Track
        rounded_rect(cr, 0, 0, w, h, rad)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.075)
        cr.fill_preserve()
        cr.set_line_width(1.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.10)
        cr.stroke()

        cr.select_font_face("Cantarell", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(11.5)
        l_ext = cr.text_extents(self._left_label)
        left_end = 14.0 + l_ext.width + 10.0

        cr.select_font_face("JetBrains Mono", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(11.5)
        r_ext = cr.text_extents(self._right_label)
        right_start = w - r_ext.width - 14.0 - 8.0

        # Lighter translucent fill capsule
        fw = max(h, w * self._progress) if self._progress > 0.02 else 0.0
        if fw > 0:
            rounded_rect(cr, 0, 0, fw, h, rad)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.16)
            cr.fill()

            # Vertical crisp white thumb inside right edge of fill (avoid overlapping either label)
            thumb_x = fw - 10.0
            if left_end <= thumb_x <= right_start:
                cr.set_line_cap(cairo.LINE_CAP_ROUND)
                cr.set_line_width(2.5)
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.92)
                cr.move_to(thumb_x, 9.0)
                cr.line_to(thumb_x, h - 9.0)
                cr.stroke()

        cr.select_font_face("Cantarell", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(11.5)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.92)
        cr.move_to(14.0, h / 2.0 + l_ext.height / 2.0 - 1.0)
        cr.show_text(self._left_label)

        cr.select_font_face("JetBrains Mono", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(11.5)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.92)
        cr.move_to(w - r_ext.width - 14.0 - r_ext.x_bearing, h / 2.0 + r_ext.height / 2.0 - 1.0)
        cr.show_text(self._right_label)
        return False


class ElevatedWeekStrip(Gtk.DrawingArea):
    """Image 6 inspired 7-day squircle strip; clickable to toggle off-days with hover feedback."""

    def __init__(self, on_day_click=None) -> None:
        super().__init__()
        self._days: list[DayNodeState] = []
        self._on_day_click = on_day_click
        self._hover_idx: int = -1
        self.set_size_request(280, 62)
        self.add_events(
            Gdk.EventMask.BUTTON_PRESS_MASK
            | Gdk.EventMask.POINTER_MOTION_MASK
            | Gdk.EventMask.LEAVE_NOTIFY_MASK
        )
        self.connect("draw", self._on_draw)
        self.connect("motion-notify-event", self._on_motion)
        self.connect("leave-notify-event", self._on_leave)
        self.connect("button-press-event", self._on_press)

    def set_days(self, days: Sequence[DayNodeState]) -> None:
        self._days = list(days)
        self.queue_draw()

    def _hit_index(self, px: float) -> int:
        if not self._days:
            return -1
        w = max(140.0, float(self.get_allocation().width))
        n = len(self._days)
        gap = 6.0
        tile_w = (w - gap * (n - 1)) / n
        for i in range(n):
            x = i * (tile_w + gap)
            if x <= px <= x + tile_w:
                return i
        return -1

    def _on_motion(self, _w: Gtk.Widget, ev: Gdk.EventMotion) -> bool:
        idx = self._hit_index(ev.x)
        if idx != self._hover_idx:
            self._hover_idx = idx
            win = self.get_window()
            if 0 <= idx < len(self._days):
                d = self._days[idx]
                hrs = f"{d.hours:.1f}h" if d.hours > 0 else ("Off-Day" if d.status == "off_day" else "No hours")
                self.set_tooltip_text(f"{d.date_iso} · {hrs} (click to toggle Off-Day)")
                if win:
                    win.set_cursor(Gdk.Cursor.new_from_name(self.get_display(), "pointer"))
            else:
                self.set_tooltip_text(None)
                if win:
                    win.set_cursor(None)
            self.queue_draw()
        return False

    def _on_leave(self, _w: Gtk.Widget, _ev) -> bool:
        if self._hover_idx != -1:
            self._hover_idx = -1
            win = self.get_window()
            if win:
                win.set_cursor(None)
            self.queue_draw()
        return False

    def _on_press(self, _w: Gtk.Widget, ev: Gdk.EventButton) -> bool:
        if ev.button == 1 and self._on_day_click:
            idx = self._hit_index(ev.x)
            if 0 <= idx < len(self._days):
                self._on_day_click(self._days[idx].date_iso)
                return True
        return False

    def _on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        w = max(140.0, float(alloc.width))
        if not self._days:
            return False

        n = len(self._days)
        gap = 6.0
        tile_w = (w - gap * (n - 1)) / n
        letters = ("M", "T", "W", "T", "F", "S", "S")

        for i, d in enumerate(self._days):
            x = i * (tile_w + gap)
            is_today = d.is_today or d.status == "active"
            is_off_logged = d.status == "off_day" and d.hours >= 0.05
            is_hover = i == self._hover_idx
            ty = 2.0 if is_today else 6.0
            th = 56.0 if is_today else 44.0

            rounded_rect(cr, x, ty, tile_w, th, 12.0)
            if is_today:
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.16 if is_hover else 0.14)
                cr.fill_preserve()
                cr.set_line_width(1.0)
                if d.status == "off_day":
                    cr.set_source_rgba(*BRAND_PALETTE["amber"], 0.45 if is_hover else 0.34)
                else:
                    cr.set_source_rgba(1.0, 1.0, 1.0, 0.30 if is_hover else 0.22)
                cr.stroke()
            elif d.status == "completed":
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.12 if is_hover else 0.08)
                cr.fill_preserve()
                cr.set_line_width(1.0)
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.20 if is_hover else 0.10)
                cr.stroke()
            elif is_off_logged:
                # Merged Off-Day + Logged hours: counts toward 30h, skipped from 7/7
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.10 if is_hover else 0.06)
                cr.fill_preserve()
                cr.set_line_width(1.0)
                cr.set_source_rgba(*BRAND_PALETTE["amber"], 0.34 if is_hover else 0.24)
                cr.stroke()
            else:
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.09 if is_hover else 0.045)
                if is_hover:
                    cr.fill_preserve()
                    cr.set_line_width(1.0)
                    cr.set_source_rgba(1.0, 1.0, 1.0, 0.18)
                    cr.stroke()
                else:
                    cr.fill()

            try:
                wd = date.fromisoformat(d.date_iso).weekday()
                wd_txt = letters[wd]
            except ValueError:
                wd_txt = str(d.index)

            # Weekday letter + coral live dot on today
            cr.select_font_face("Cantarell", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(10.0)
            w_ext = cr.text_extents(wd_txt)
            cr.set_source_rgba(1, 1, 1, 0.78 if is_today else 0.56)
            text_x = x + tile_w / 2.0 - w_ext.width / 2.0 - (4.5 if is_today else 0.0)
            cr.move_to(text_x, ty + 16.0)
            cr.show_text(wd_txt)

            if is_today:
                dot_rgb = BRAND_PALETTE["amber"] if d.status == "off_day" else BRAND_PALETTE["coral"]
                cr.set_source_rgba(*dot_rgb, 1.0)
                cr.arc(text_x + w_ext.width + 6.0, ty + 12.5, 3.2, 0, 2 * math.pi)
                cr.fill()

            # Hours or Off below
            if d.hours >= 0.05:
                val_txt = f"{d.hours:.1f}" if d.hours % 1 >= 0.05 else f"{int(d.hours)}h"
            elif d.status == "off_day":
                val_txt = "Off"
            else:
                val_txt = "·"

            cr.select_font_face("JetBrains Mono", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(13.5 if is_today else 11.0)
            v_ext = cr.text_extents(val_txt)
            cr.set_source_rgba(1, 1, 1, 0.98 if (is_today or d.hours > 0) else 0.48)
            y_val = ty + (35.0 if (is_today and d.status == "off_day" and d.hours >= 0.05) else (39.0 if is_today else (30.0 if is_off_logged else 33.0)))
            cr.move_to(x + tile_w / 2.0 - v_ext.width / 2.0 - v_ext.x_bearing, y_val)
            cr.show_text(val_txt)

            if d.status == "off_day" and (d.hours >= 0.05 or is_today):
                cr.select_font_face("Cantarell", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
                cr.set_font_size(8.0)
                off_ext = cr.text_extents("OFF")
                cr.set_source_rgba(*BRAND_PALETTE["amber"], 0.85)
                cr.move_to(x + tile_w / 2.0 - off_ext.width / 2.0 - off_ext.x_bearing, ty + th - 4.5)
                cr.show_text("OFF")
        return False


class DualArcGauge(Gtk.DrawingArea):
    """Image 5 inspired concentric dual-arc semi-circular gauge with dotted halo."""

    def __init__(self) -> None:
        super().__init__()
        self._outer_pct = 0.0
        self._inner_pct = 0.0
        self._target_outer = 0.0
        self._target_inner = 0.0
        self._from_outer = 0.0
        self._from_inner = 0.0
        self._anim_start = 0.0
        self._anim_dur = 0.28
        self._anim_timer = 0
        self._initialized = False
        self._center_txt = "0%"
        self.set_size_request(240, 128)
        self.connect("draw", self._on_draw)
        self.connect("destroy", lambda *_: self._stop_anim())

    def _stop_anim(self) -> None:
        if self._anim_timer:
            GLib.source_remove(self._anim_timer)
            self._anim_timer = 0

    def _tick_anim(self) -> bool:
        elapsed = time.monotonic() - self._anim_start
        t = min(1.0, max(0.0, elapsed / max(0.05, self._anim_dur)))
        eased = 1.0 - (1.0 - t) ** 3
        self._outer_pct = self._from_outer + (self._target_outer - self._from_outer) * eased
        self._inner_pct = self._from_inner + (self._target_inner - self._from_inner) * eased
        self.queue_draw()
        if t >= 1.0:
            self._outer_pct = self._target_outer
            self._inner_pct = self._target_inner
            self._anim_timer = 0
            return False
        return True

    def set_data(self, outer_pct: float, inner_pct: float, center_txt: str) -> None:
        out_t = max(0.0, min(1.0, outer_pct))
        in_t = max(0.0, min(1.0, inner_pct))
        self._center_txt = center_txt
        if not self._initialized or (abs(out_t - self._outer_pct) <= 0.002 and abs(in_t - self._inner_pct) <= 0.002):
            self._stop_anim()
            self._outer_pct = out_t
            self._inner_pct = in_t
            self._target_outer = out_t
            self._target_inner = in_t
            self._initialized = True
            self.queue_draw()
            return
        self._target_outer = out_t
        self._target_inner = in_t
        self._from_outer = self._outer_pct
        self._from_inner = self._inner_pct
        self._anim_dur = 0.24
        self._anim_start = time.monotonic()
        if not self._anim_timer:
            self._anim_timer = GLib.timeout_add(16, self._tick_anim)

    def replay(self, duration: float = 0.28) -> None:
        if self._target_outer <= 0.01 and self._target_inner <= 0.01:
            return
        self._stop_anim()
        self._outer_pct = 0.0
        self._inner_pct = 0.0
        self._from_outer = 0.0
        self._from_inner = 0.0
        self._anim_dur = max(0.12, duration)
        self._anim_start = time.monotonic()
        self._anim_timer = GLib.timeout_add(16, self._tick_anim)
        self.queue_draw()

    def _on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        cx = alloc.width / 2.0
        cy = alloc.height - 14.0
        r_halo = 86.0
        r_out = 72.0
        r_in = 54.0

        start_a = math.pi * 0.90
        end_a = math.pi * 2.10
        sweep = end_a - start_a

        # Dotted outer halo
        for i in range(21):
            a = start_a + (i / 20.0) * sweep
            dx = cx + r_halo * math.cos(a)
            dy = cy + r_halo * math.sin(a)
            cr.set_source_rgba(245 / 255, 176 / 255, 65 / 255, 0.28)
            cr.arc(dx, dy, 1.5, 0, 2 * math.pi)
            cr.fill()

        cr.set_line_cap(cairo.LINE_CAP_ROUND)

        # Outer track + gold arc (Period)
        cr.set_line_width(9.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.08)
        cr.arc(cx, cy, r_out, start_a, end_a)
        cr.stroke()
        if self._outer_pct > 0.01:
            cr.set_source_rgba(*BRAND_PALETTE["amber"], 0.96)
            cr.arc(cx, cy, r_out, start_a, start_a + sweep * self._outer_pct)
            cr.stroke()

        # Inner track + magenta/coral arc (Today)
        cr.set_line_width(9.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.08)
        cr.arc(cx, cy, r_in, start_a, end_a)
        cr.stroke()
        if self._inner_pct > 0.01:
            cr.set_source_rgba(*BRAND_PALETTE["magenta"], 0.96)
            cr.arc(cx, cy, r_in, start_a, start_a + sweep * self._inner_pct)
            cr.stroke()

        # Bold center figure
        cr.select_font_face("SF Mono", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(28.0)
        ext = cr.text_extents(self._center_txt)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.98)
        cr.move_to(cx - ext.width / 2.0 - ext.x_bearing, cy - 8.0)
        cr.show_text(self._center_txt)
        return False


class MicroVisual(Gtk.DrawingArea):
    """Image 1 inspired minimalist micro-charts & circular icons."""

    def __init__(self, kind: str, w: int = 56, h: int = 24) -> None:
        super().__init__()
        self._kind = kind
        self._values: list[float] = [0.2, 0.5, 0.8, 0.6, 0.9, 0.4]
        self.set_size_request(w, h)
        self.connect("draw", self._on_draw)

    def set_values(self, values: Sequence[float]) -> None:
        if values:
            self._values = list(values)
            self.queue_draw()

    def _on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        w = float(alloc.width)
        h = float(alloc.height)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)

        if self._kind == "bars":
            vals = self._values[:7]
            bw = 2.5
            gap = (w - len(vals) * bw) / max(1, len(vals) - 1)
            for i, v in enumerate(vals):
                bh = max(3.0, min(h - 2.0, v * (h - 2.0)))
                x = i * (bw + gap)
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.85 if v > 0.5 else 0.35)
                cr.move_to(x + bw / 2.0, h - 1.0)
                cr.line_to(x + bw / 2.0, h - 1.0 - bh)
                cr.set_line_width(bw)
                cr.stroke()
        elif self._kind == "wave":
            vals = self._values[-6:]
            cr.set_line_width(1.5)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.50)
            pts = [(i / max(1, len(vals) - 1) * (w - 8) + 4, h - 4 - v * (h - 8)) for i, v in enumerate(vals)]
            cr.move_to(*pts[0])
            for i in range(1, len(pts)):
                mx = (pts[i - 1][0] + pts[i][0]) / 2.0
                cr.curve_to(mx, pts[i - 1][1], mx, pts[i][1], pts[i][0], pts[i][1])
            cr.stroke()
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.96)
            cr.arc(pts[-1][0], pts[-1][1], 2.3, 0, 2 * math.pi)
            cr.fill()
        elif self._kind == "dots_line":
            y = h / 2.0
            cr.set_line_width(1.0)
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.30)
            cr.move_to(4, y)
            cr.line_to(w - 4, y)
            cr.stroke()
            for i in range(5):
                cx = 4 + (i / 4.0) * (w - 8)
                cr.set_source_rgba(1.0, 1.0, 1.0, 0.95 if i == 4 else 0.55)
                cr.arc(cx, y, 4.2 if i == 4 else 2.2, 0, 2 * math.pi)
                cr.fill()
        elif self._kind == "dot_matrix":
            cols = 7
            for r_i in range(2):
                for c_i in range(cols):
                    cx = 4 + (c_i / (cols - 1)) * (w - 8)
                    cy = 6 + r_i * (h - 12)
                    cr.set_source_rgba(1.0, 1.0, 1.0, 0.92 if (r_i == 1 and c_i == 3) else 0.28)
                    cr.arc(cx, cy, 1.7, 0, 2 * math.pi)
                    cr.fill()
        return False


class KitGlyph(Gtk.DrawingArea):
    """Minimal monochrome vector glyph for circular/squircle badges."""

    def __init__(self, kind: str, size: int = 16, rgba: tuple[float, float, float, float] = (1, 1, 1, 0.92)) -> None:
        super().__init__()
        self._kind = kind
        self._rgba = rgba
        self.set_size_request(size, size)
        self.connect("draw", self._on_draw)

    def _on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        cx, cy = alloc.width / 2.0, alloc.height / 2.0
        s = min(alloc.width, alloc.height) * 0.56
        cr.translate(cx, cy)
        cr.set_source_rgba(*self._rgba)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.set_line_width(1.6)

        if self._kind == "arrow_ne":
            cr.move_to(-s * 0.25, s * 0.25)
            cr.line_to(s * 0.25, -s * 0.25)
            cr.move_to(-s * 0.05, -s * 0.25)
            cr.line_to(s * 0.25, -s * 0.25)
            cr.line_to(s * 0.25, s * 0.05)
            cr.stroke()
        elif self._kind == "bolt":
            cr.move_to(s * 0.08, -s * 0.40)
            cr.line_to(-s * 0.24, s * 0.04)
            cr.line_to(s * 0.02, s * 0.04)
            cr.line_to(-s * 0.08, s * 0.40)
            cr.line_to(s * 0.24, -s * 0.04)
            cr.line_to(-s * 0.02, -s * 0.04)
            cr.close_path()
            cr.fill()
        elif self._kind == "lock":
            bw, bh = s * 0.62, s * 0.44
            rounded_rect(cr, -bw / 2, -s * 0.02, bw, bh, 2.0)
            cr.stroke()
            cr.arc(0, -s * 0.09, s * 0.18, math.pi, 2 * math.pi)
            cr.stroke()
        elif self._kind == "hourglass":
            cr.move_to(-s * 0.26, -s * 0.36)
            cr.line_to(s * 0.26, -s * 0.36)
            cr.line_to(-s * 0.26, s * 0.36)
            cr.line_to(s * 0.26, s * 0.36)
            cr.close_path()
            cr.stroke()
        elif self._kind == "gear":
            ri, ro = s * 0.18, s * 0.38
            cr.arc(0, 0, ri, 0, 2 * math.pi)
            cr.stroke()
            for i in range(6):
                a = i * math.pi / 3.0
                cr.move_to(math.cos(a) * (ri + 1.2), math.sin(a) * (ri + 1.2))
                cr.line_to(math.cos(a) * ro, math.sin(a) * ro)
                cr.stroke()
        elif self._kind == "refresh":
            r = s * 0.38
            cr.arc(0, 0, r, -math.pi * 0.35, math.pi * 1.25)
            cr.stroke()
            ax, ay = r * math.cos(-math.pi * 0.35), r * math.sin(-math.pi * 0.35)
            cr.move_to(ax - s * 0.18, ay)
            cr.line_to(ax + s * 0.02, ay + s * 0.04)
            cr.line_to(ax + s * 0.02, ay - s * 0.18)
            cr.stroke()
        elif self._kind == "link":
            cr.arc(-s * 0.14, 0, s * 0.20, math.pi * 0.5, math.pi * 1.5)
            cr.stroke()
            cr.arc(s * 0.14, 0, s * 0.20, -math.pi * 0.5, math.pi * 0.5)
            cr.stroke()
        elif self._kind == "close":
            d = s * 0.28
            cr.move_to(-d, -d)
            cr.line_to(d, d)
            cr.move_to(d, -d)
            cr.line_to(-d, d)
            cr.stroke()
        return False


PROFILE_MESH_PALETTES = (
    # (base_rgb, highlight_waves_rgb[3], deep_ridge_rgb)
    ((0.028, 0.355, 0.200), ((0.290, 0.870, 0.480), (0.200, 0.800, 0.420), (0.140, 0.720, 0.380)), (0.015, 0.200, 0.140)),
    ((0.035, 0.195, 0.490), ((0.220, 0.620, 0.980), (0.140, 0.480, 0.920), (0.180, 0.720, 0.960)), (0.020, 0.095, 0.300)),
    ((0.240, 0.085, 0.440), ((0.660, 0.360, 0.960), (0.520, 0.240, 0.880), (0.760, 0.440, 0.920)), (0.130, 0.040, 0.260)),
    ((0.420, 0.065, 0.145), ((0.920, 0.280, 0.420), (0.820, 0.180, 0.320), (0.960, 0.400, 0.360)), (0.230, 0.025, 0.080)),
    ((0.025, 0.310, 0.365), ((0.140, 0.820, 0.780), (0.100, 0.700, 0.860), (0.240, 0.880, 0.720)), (0.012, 0.170, 0.220)),
    ((0.440, 0.165, 0.055), ((0.950, 0.500, 0.180), (0.880, 0.360, 0.140), (0.960, 0.620, 0.240)), (0.240, 0.075, 0.025)),
    ((0.085, 0.115, 0.420), ((0.360, 0.450, 0.980), (0.260, 0.340, 0.920), (0.480, 0.400, 0.960)), (0.040, 0.055, 0.240)),
    ((0.380, 0.065, 0.295), ((0.880, 0.280, 0.680), (0.760, 0.180, 0.560), (0.940, 0.420, 0.640)), (0.200, 0.025, 0.165)),
    ((0.160, 0.315, 0.075), ((0.520, 0.800, 0.240), (0.380, 0.720, 0.200), (0.620, 0.840, 0.300)), (0.085, 0.180, 0.040)),
    ((0.085, 0.215, 0.315), ((0.280, 0.660, 0.840), (0.200, 0.520, 0.760), (0.380, 0.740, 0.820)), (0.040, 0.115, 0.190)),
)


def student_hash(seed_text: str) -> int:
    h = 2166136261
    for ch in seed_text.strip().lower():
        h ^= ord(ch)
        h = (h * 16777619) & 0xFFFFFFFF
    return h


def notch_ear_path(
    cr: cairo.Context,
    w: float,
    h: float,
    ear: float = 14.0,
    br: float = 22.0,
    inset_y: float = 0.0,
) -> None:
    """Trace Apple-style Dynamic Notch path with top concave ears and rounded bottom corners."""
    e = max(0.0, min(ear, w / 4.0, h / 2.5))
    inner_w = max(4.0, w - 2.0 * e)
    r = max(0.0, min(br, inner_w / 2.0, max(1.0, (h - inset_y) - e)))
    k = 0.5522847498

    cr.new_sub_path()
    cr.move_to(0.0, inset_y)
    cr.line_to(w, inset_y)
    if e > 0.5:
        cr.curve_to(w - e * k, inset_y, w - e, inset_y + e * (1.0 - k), w - e, inset_y + e)
    else:
        cr.line_to(w - e, inset_y)
    cr.line_to(w - e, h - r)
    if r > 0.5:
        cr.arc(w - e - r, h - r, r, 0.0, math.pi / 2.0)
    else:
        cr.line_to(w - e, h)
    cr.line_to(e + r, h)
    if r > 0.5:
        cr.arc(e + r, h - r, r, math.pi / 2.0, math.pi)
    else:
        cr.line_to(e, h)
    cr.line_to(e, inset_y + e)
    if e > 0.5:
        cr.curve_to(e, inset_y + e * (1.0 - k), e * k, inset_y, 0.0, inset_y)
    cr.close_path()


def stroke_notch_ear_outline(
    cr: cairo.Context,
    w: float,
    h: float,
    ear: float = 14.0,
    br: float = 22.0,
) -> None:
    """Stroke only the sides, concave top ears, and bottom edge (leaving the top seam borderless)."""
    e = max(0.0, min(ear, w / 4.0, h / 2.5))
    inner_w = max(4.0, w - 2.0 * e)
    r = max(0.0, min(br, inner_w / 2.0, max(1.0, h - e)))
    k = 0.5522847498
    hb = h - 0.5

    cr.new_sub_path()
    cr.move_to(w - 0.5, 0.5)
    if e > 0.5:
        cr.curve_to(w - 0.5 - e * k, 0.5, w - e - 0.5, 0.5 + e * (1.0 - k), w - e - 0.5, 0.5 + e)
    cr.line_to(w - e - 0.5, hb - r)
    if r > 0.5:
        cr.arc(w - e - 0.5 - r, hb - r, r, 0.0, math.pi / 2.0)
    cr.line_to(e + 0.5 + r, hb)
    if r > 0.5:
        cr.arc(e + 0.5 + r, hb - r, r, math.pi / 2.0, math.pi)
    cr.line_to(e + 0.5, 0.5 + e)
    if e > 0.5:
        cr.curve_to(e + 0.5, 0.5 + e * (1.0 - k), 0.5 + e * k, 0.5, 0.5, 0.5)
    cr.stroke()


def notch_clip_path(cr: cairo.Context, w: float, h: float, br: float = 24.0, ear: float = 0.0) -> None:
    if ear > 0.5:
        notch_ear_path(cr, w, h, ear=ear, br=br)
        return
    r = min(br, w / 2.0, h / 2.0)
    cr.new_sub_path()
    cr.move_to(0.0, 0.0)
    cr.line_to(w, 0.0)
    cr.line_to(w, h - r)
    cr.arc(w - r, h - r, r, 0.0, math.pi / 2.0)
    cr.line_to(r, h)
    cr.arc(r, h - r, r, math.pi / 2.0, math.pi)
    cr.close_path()


def paint_profile_mesh(
    cr: cairo.Context,
    w: float,
    h: float,
    seed_text: str,
    *,
    radius: float = 24.0,
    ear: float = 0.0,
    top_flat: bool = True,
    alpha: float = 1.0,
    base_black: bool = True,
    stroke_border: bool = False,
) -> None:
    """Paint the deterministic student wavy gradient mesh with rounded edges."""
    if w <= 2 or h <= 2 or alpha <= 0.004:
        return
    hval = student_hash(seed_text or "student")
    base_rgb, waves, ridge = PROFILE_MESH_PALETTES[hval % len(PROFILE_MESH_PALETTES)]
    jx = (((hval >> 8) & 0xFF) / 255.0 - 0.5) * 0.16
    jy = (((hval >> 16) & 0xFF) / 255.0 - 0.5) * 0.14

    cr.save()
    if top_flat:
        notch_clip_path(cr, w, h, radius, ear=ear)
    elif radius <= 0.1:
        cr.rectangle(0.0, 0.0, w, h)
    else:
        rounded_rect(cr, 0.5, 0.5, w - 1.0, h - 1.0, radius)
    cr.clip()

    if base_black:
        cr.set_source_rgb(0.0, 0.0, 0.0)
        cr.paint()

    if alpha < 0.999:
        cr.push_group()

    cr.set_source_rgb(*base_rgb)
    cr.paint()

    diag = max(w, h)
    w0, w1, w2 = waves
    blobs = [
        (w * (0.10 + jx), h * (0.34 + jy), diag * 0.64, (*w0, 0.88), (*base_rgb, 0.0)),
        (w * (0.56 - jx * 0.6), h * (0.76 - jy * 0.6), diag * 0.68, (*w1, 0.82), (*base_rgb, 0.0)),
        (w * (0.92 + jx * 0.4), h * (0.58 + jy * 0.7), diag * 0.58, (*w2, 0.78), (*base_rgb, 0.0)),
        (w * (0.80 - jx * 0.7), h * (0.14 - jy * 0.5), diag * 0.64, (*ridge, 0.88), (*ridge, 0.0)),
        (w * (0.44 + jx * 0.5), h * (0.44 - jy * 0.5), diag * 0.48, (*ridge, 0.66), (*ridge, 0.0)),
        (w * (0.18 - jx * 0.4), h * (0.05 + jy * 0.4), diag * 0.42, (*ridge, 0.68), (*ridge, 0.0)),
    ]
    for cx, cy, rad, c0, c1 in blobs:
        pat = cairo.RadialGradient(cx, cy, 0.0, cx, cy, rad)
        pat.add_color_stop_rgba(0.0, *c0)
        pat.add_color_stop_rgba(0.55, c0[0], c0[1], c0[2], c0[3] * 0.45)
        pat.add_color_stop_rgba(1.0, *c1)
        cr.set_source(pat)
        cr.paint()

    sheen = cairo.LinearGradient(0.0, 0.0, 0.0, h)
    sheen.add_color_stop_rgba(0.0, 1.0, 1.0, 1.0, 0.10)
    sheen.add_color_stop_rgba(0.45, 1.0, 1.0, 1.0, 0.00)
    sheen.add_color_stop_rgba(1.0, 0.0, 0.0, 0.0, 0.14)
    cr.set_source(sheen)
    cr.paint()

    if alpha < 0.999:
        cr.pop_group_to_source()
        cr.paint_with_alpha(alpha)
    cr.restore()

    if stroke_border and not top_flat:
        cr.new_path()
        rounded_rect(cr, 0.5, 0.5, w - 1.0, h - 1.0, radius)
        cr.set_line_width(1.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.22)
        cr.stroke()


class CircularAvatar(Gtk.DrawingArea):
    """Circular 42 Intra student avatar with clean cream/navy monogram fallback."""

    def __init__(self, size: int = 56) -> None:
        super().__init__()
        self._size = size
        self._pixbuf: GdkPixbuf.Pixbuf | None = None
        self._loaded_path = ""
        self._initials = "42"
        self.set_size_request(size, size)
        self.connect("draw", self._on_draw)

    def set_profile(self, avatar_path: str, display_name: str, login: str) -> None:
        src = (display_name or login or "42").strip()
        parts = [p for p in src.replace("-", " ").split() if p]
        if len(parts) >= 2:
            new_initials = (parts[0][0] + parts[1][0]).upper()
        elif parts:
            new_initials = parts[0][:2].upper()
        else:
            new_initials = "42"

        changed = new_initials != self._initials
        self._initials = new_initials

        if avatar_path != self._loaded_path:
            changed = True
            self._loaded_path = avatar_path
            self._pixbuf = None
            if avatar_path and Path(avatar_path).is_file():
                try:
                    raw = GdkPixbuf.Pixbuf.new_from_file(avatar_path)
                    rw, rh = raw.get_width(), raw.get_height()
                    if rw > 0 and rh > 0:
                        if rw != rh:
                            side = min(rw, rh)
                            raw = raw.new_subpixbuf((rw - side) // 2, (rh - side) // 2, side, side)
                        self._pixbuf = raw.scale_simple(self._size, self._size, GdkPixbuf.InterpType.BILINEAR)
                except GLib.Error:
                    self._pixbuf = None
        if changed:
            self.queue_draw()

    def _on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        s = float(min(alloc.width, alloc.height))
        cx = alloc.width / 2.0
        cy = alloc.height / 2.0
        r = max(8.0, s / 2.0 - 1.5)

        cr.save()
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.clip()
        if self._pixbuf is not None:
            Gdk.cairo_set_source_pixbuf(cr, self._pixbuf, cx - r, cy - r)
            cr.paint()
        else:
            cr.set_source_rgba(0.969, 0.961, 0.933, 1.0)
            cr.paint()
            cr.select_font_face("SF Pro Display", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
            cr.set_font_size(max(13.0, s * 0.34))
            ext = cr.text_extents(self._initials)
            cr.set_source_rgba(0.051, 0.145, 0.247, 1.0)
            cr.move_to(cx - ext.width / 2.0 - ext.x_bearing, cy + ext.height / 2.0 - 1.0)
            cr.show_text(self._initials)
        cr.restore()

        cr.new_path()
        cr.set_line_width(1.5)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.42)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.stroke()
        return False


class ProfileGlyph(Gtk.DrawingArea):
    """Crisp vector glyphs for Profile & About cards (star, card, campus, bookmark, arrow)."""

    def __init__(self, kind: str, size: int = 15, color: tuple[float, float, float] = (1.0, 1.0, 1.0)) -> None:
        super().__init__()
        self._kind = kind
        self._color = color
        self.set_size_request(size, size)
        self.connect("draw", self._on_draw)

    def _on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        w = float(alloc.width)
        h = float(alloc.height)
        cx, cy = w / 2.0, h / 2.0
        s = min(w, h)
        cr.set_source_rgba(*self._color, 0.96)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)

        if self._kind == "star":
            r_out, r_in = s * 0.44, s * 0.19
            for i in range(10):
                ang = -math.pi / 2.0 + i * math.pi / 5.0
                r = r_out if i % 2 == 0 else r_in
                x = cx + r * math.cos(ang)
                y = cy + r * math.sin(ang)
                if i == 0:
                    cr.move_to(x, y)
                else:
                    cr.line_to(x, y)
            cr.close_path()
            cr.fill()
        elif self._kind == "card":
            cw, ch = s * 0.72, s * 0.78
            rounded_rect(cr, cx - cw / 2.0, cy - ch / 2.0, cw, ch, 2.2)
            cr.fill()
            cr.set_source_rgba(0.0, 0.0, 0.0, 0.92)
            cr.set_line_width(1.3)
            for dy in (-ch * 0.18, 0.0, ch * 0.18):
                cr.move_to(cx - cw * 0.24, cy + dy)
                cr.line_to(cx + cw * 0.24, cy + dy)
                cr.stroke()
        elif self._kind == "campus":
            cr.arc(cx, cy - s * 0.15, s * 0.17, 0, 2 * math.pi)
            cr.fill()
            cr.new_path()
            cr.arc(cx, cy + s * 0.34, s * 0.34, math.pi * 1.10, math.pi * 1.90)
            cr.close_path()
            cr.fill()
        elif self._kind == "bookmark":
            bw, bh = s * 0.54, s * 0.68
            x0, y0 = cx - bw / 2.0, cy - bh / 2.0 + 0.5
            cr.set_line_width(1.6)
            cr.move_to(x0, y0)
            cr.line_to(x0 + bw, y0)
            cr.line_to(x0 + bw, y0 + bh)
            cr.line_to(cx, y0 + bh * 0.72)
            cr.line_to(x0, y0 + bh)
            cr.close_path()
            cr.stroke()
        elif self._kind == "arrow_right":
            cr.set_line_width(1.8)
            cr.move_to(cx - s * 0.28, cy)
            cr.line_to(cx + s * 0.28, cy)
            cr.move_to(cx + s * 0.06, cy - s * 0.22)
            cr.line_to(cx + s * 0.28, cy)
            cr.line_to(cx + s * 0.06, cy + s * 0.22)
            cr.stroke()
        return False
