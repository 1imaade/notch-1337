"""Apple visionOS-inspired two-pane glass Preferences window (2-color neutral glass + white)."""

from __future__ import annotations

import math
import random
import time
from dataclasses import replace
from typing import Callable

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk

from .. import __version__
from ..constants import APP_DISPLAY_NAME, GITHUB_REPO
from ..i18n import tr
from ..models import AppConfig, DashboardState
from ..platform.autostart import (
    SHORTCUT_LABELS,
    install_gnome_extension,
    is_gnome_extension_enabled,
    locate_asset,
    uninstall_widget,
)
from ..platform.idle_alert import SOUND_PRESETS, parse_hex_rgb
from ..time_utils import casablanca_today_iso
from .brand_kit import (
    CircularAvatar,
    KitGlyph,
    ProfileGlyph,
    install_brand_css,
    paint_profile_mesh,
    rounded_rect,
)

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
_AUTHOR_NAME = "Aimad Ait Lachgar"
_AUTHOR_LOGIN = "aait-lac"
_AUTHOR_GITHUB = "1imaade"

# Two-color visionOS design system:
# 1) Smoked neutral glass surfaces/borders/text
# 2) Crisp white (#FFFFFF) active accent (only sidebar category icons & About mesh stay colorful)
VISION_TOKENS = {
    "win_w": 860,
    "win_h": 660,
    "sidebar_w": 236,
    "combo_w": 268,
    "spin_w": 144,
    "radius": 30.0,
    "glass_top_rgba": (26 / 255.0, 25 / 255.0, 24 / 255.0, 0.96),
    "glass_mid_rgba": (19 / 255.0, 18 / 255.0, 18 / 255.0, 0.97),
    "glass_bot_rgba": (13 / 255.0, 12 / 255.0, 12 / 255.0, 0.98),
    "sidebar_tint_rgba": (6 / 255.0, 6 / 255.0, 6 / 255.0, 0.48),
    "rim_tl_rgba": (1.0, 1.0, 1.0, 0.42),
    "rim_mid_rgba": (1.0, 1.0, 1.0, 0.12),
    "rim_br_rgba": (1.0, 1.0, 1.0, 0.26),
    "divider_rgba": (0.0, 0.0, 0.0, 0.45),
    "divider_spec_rgba": (1.0, 1.0, 1.0, 0.10),
    "grabber_rgba": (1.0, 1.0, 1.0, 0.36),
    "pill_bg_css": "rgba(255, 255, 255, 0.045)",
    "pill_border_css": "rgba(255, 255, 255, 0.10)",
    "control_bg_css": "rgba(255, 255, 255, 0.10)",
    "control_hover_css": "rgba(255, 255, 255, 0.18)",
    "control_border_css": "rgba(255, 255, 255, 0.18)",
    "accent_solid_css": "#FFFFFF",
    "accent_on_ink_css": "#141210",
    "switch_off_css": "rgba(0, 0, 0, 0.34)",
    "switch_on_css": "rgba(255, 255, 255, 0.40)",
    "text_primary_css": "#FFFFFF",
    "text_muted_css": "rgba(255, 255, 255, 0.56)",
    "menu_bg_css": "rgba(24, 22, 21, 0.96)",
}

_SIDEBAR_GROUPS: tuple[tuple[tuple[str, str, str, str], ...], ...] = (
    (
        ("bar", "General", "general", "#787C84"),
        ("targets", "Targets & Pacing", "targets", "#3B82F6"),
        ("offdays", "Off-Days", "offdays", "#6366F1"),
    ),
    (
        ("alerts", "Notifications", "alerts", "#EF4444"),
        ("accounts", "Accounts", "accounts", "#22C55E"),
        ("system", "System", "system", "#F59E0B"),
    ),
    (
        ("about", "About", "about", "#0EA5E9"),
    ),
)

_PLACEMENT_OPTIONS = (
    ("center", "Center (Dynamic Island)"),
    ("bar_right", "Inside Top Bar (Near Storage)"),
)
_LANGUAGE_OPTIONS = (
    ("en", "English"),
    ("fr", "Français"),
    ("ar", "العربية (RTL)"),
)
_TARGET_MODE_OPTIONS = (
    ("auto", "Auto (Spread across period)"),
    ("manual", "Manual fixed daily target"),
)
_BROWSER_OPTIONS = (
    ("auto", "Auto (Firefox / Chrome / WebKit)"),
    ("firefox", "Firefox / Forks"),
    ("zen", "Zen Browser"),
    ("chrome", "Google Chrome"),
    ("brave", "Brave"),
    ("chromium", "Chromium"),
    ("webkit", "Built-In WebKit Store Only"),
)


def _build_vision_css() -> str:
    t = VISION_TOKENS
    return f"""
@define-color placeholder_text_color {t["text_muted_css"]};

window.prefs-shell.vision-prefs {{
    background-color: transparent;
    background-image: none;
    color: {t["text_primary_css"]};
}}

.prefs-shell.vision-prefs .vision-search-box {{
    background-color: rgba(0, 0, 0, 0.28);
    background-image: linear-gradient(180deg, rgba(0, 0, 0, 0.16) 0%, rgba(255, 255, 255, 0.03) 100%);
    border: 1px solid rgba(255, 255, 255, 0.14);
    box-shadow: inset 0 1px 3px rgba(0, 0, 0, 0.36), 0 1px 0 rgba(255, 255, 255, 0.10);
    border-radius: 999px;
    padding: 4px 12px;
    min-height: 32px;
}}

.prefs-shell.vision-prefs entry.vision-search-entry,
.prefs-shell.vision-prefs entry.vision-search-entry:focus {{
    background-color: transparent;
    background-image: none;
    border: none;
    box-shadow: none;
    padding: 2px 4px;
    font-size: 12.5px;
    color: {t["text_primary_css"]};
    caret-color: {t["accent_solid_css"]};
}}

.prefs-shell.vision-prefs entry.vision-search-entry placeholder,
.prefs-shell.vision-prefs entry placeholder {{
    color: {t["text_muted_css"]};
}}

.prefs-shell.vision-prefs entry {{
    background-color: {t["control_bg_css"]};
    background-image: none;
    border: 1px solid {t["control_border_css"]};
    border-radius: 10px;
    color: {t["text_primary_css"]};
    caret-color: {t["accent_solid_css"]};
}}

.prefs-shell.vision-prefs entry:focus {{
    border-color: rgba(255, 255, 255, 0.42);
}}

.prefs-shell.vision-prefs .vision-nav-btn {{
    background-color: transparent;
    background-image: none;
    border: 1px solid transparent;
    box-shadow: none;
    border-radius: 13px;
    padding: 6px 10px;
    color: rgba(255, 255, 255, 0.88);
    font-size: 13px;
    font-weight: 500;
    transition: background-color 140ms ease, border-color 140ms ease;
}}

.prefs-shell.vision-prefs .vision-nav-btn:hover {{
    background-color: rgba(255, 255, 255, 0.09);
    border-color: rgba(255, 255, 255, 0.10);
}}

.prefs-shell.vision-prefs .vision-nav-btn.active {{
    background-color: rgba(255, 255, 255, 0.14);
    background-image: linear-gradient(180deg, rgba(255, 255, 255, 0.24) 0%, rgba(255, 255, 255, 0.10) 100%);
    border-color: rgba(255, 255, 255, 0.28);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.34), 0 4px 12px rgba(0, 0, 0, 0.20);
    color: {t["text_primary_css"]};
    font-weight: 600;
}}

.prefs-shell.vision-prefs .vision-sidebar-sep {{
    background-color: rgba(255, 255, 255, 0.09);
    min-height: 1px;
    margin: 5px 8px;
}}

.prefs-shell.vision-prefs .vision-hdr-circle {{
    background-color: {t["control_bg_css"]};
    background-image: linear-gradient(180deg, rgba(255, 255, 255, 0.16) 0%, rgba(255, 255, 255, 0.04) 100%);
    border: 1px solid {t["control_border_css"]};
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.26), 0 2px 8px rgba(0, 0, 0, 0.18);
    border-radius: 999px;
    min-width: 32px;
    min-height: 32px;
    padding: 0;
    color: {t["text_primary_css"]};
}}

.prefs-shell.vision-prefs .vision-hdr-circle:hover {{
    background-color: {t["control_hover_css"]};
    border-color: rgba(255, 255, 255, 0.32);
}}

.prefs-shell.vision-prefs .vision-hdr-title {{
    font-size: 15px;
    font-weight: 700;
    color: {t["text_primary_css"]};
    letter-spacing: -0.2px;
}}

.prefs-shell.vision-prefs .vision-pill-row {{
    background-color: {t["pill_bg_css"]};
    background-image: linear-gradient(180deg, rgba(255, 255, 255, 0.075) 0%, rgba(255, 255, 255, 0.02) 100%);
    border: 1px solid {t["pill_border_css"]};
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.15), 0 3px 12px rgba(0, 0, 0, 0.14);
    border-radius: 15px;
    padding: 8px 15px;
    min-height: 40px;
}}

.prefs-shell.vision-prefs .vision-row-label {{
    font-size: 13px;
    font-weight: 500;
    color: {t["text_primary_css"]};
}}

.prefs-shell.vision-prefs .vision-row-caption {{
    font-size: 11px;
    font-weight: 400;
    color: {t["text_muted_css"]};
    margin-left: 12px;
    margin-right: 12px;
}}

.prefs-shell.vision-prefs switch {{
    background-color: {t["switch_off_css"]};
    background-image: none;
    animation: none;
    border: 1px solid {t["control_border_css"]};
    border-radius: 999px;
    min-width: 46px;
    min-height: 26px;
    color: transparent;
    box-shadow: inset 0 1px 2px rgba(0, 0, 0, 0.35);
    transition: background-color 150ms ease, border-color 150ms ease;
}}

.prefs-shell.vision-prefs switch:checked,
.prefs-shell.vision-prefs switch:checked:backdrop {{
    background-color: {t["switch_on_css"]};
    background-image: linear-gradient(180deg, rgba(255, 255, 255, 0.16) 0%, rgba(255, 255, 255, 0.04) 100%);
    animation: none;
    border-color: rgba(255, 255, 255, 0.56);
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.52), 0 0 10px rgba(255, 255, 255, 0.14);
}}

.prefs-shell.vision-prefs switch slider {{
    background-color: {t["accent_solid_css"]};
    background-image: none;
    border: none;
    border-radius: 999px;
    margin: 2px;
    min-width: 20px;
    min-height: 20px;
    box-shadow: 0 1px 4px rgba(0, 0, 0, 0.35);
}}

.prefs-shell.vision-prefs combobox button,
.prefs-shell.vision-prefs combobox button.combo {{
    background-color: {t["control_bg_css"]};
    background-image: linear-gradient(180deg, rgba(255, 255, 255, 0.12) 0%, rgba(255, 255, 255, 0.03) 100%);
    border: 1px solid {t["control_border_css"]};
    border-radius: 11px;
    padding: 5px 12px;
    color: {t["text_primary_css"]};
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.18), 0 2px 6px rgba(0, 0, 0, 0.14);
    min-height: 30px;
}}

.prefs-shell.vision-prefs combobox button:hover {{
    background-color: {t["control_hover_css"]};
    border-color: rgba(255, 255, 255, 0.28);
}}

.prefs-shell.vision-prefs combobox arrow,
.prefs-shell.vision-prefs combobox button.combo arrow {{
    background-color: transparent;
    background-image: none;
    border: none;
    box-shadow: none;
    margin: 0 0 0 8px;
    padding: 0;
    -gtk-icon-source: -gtk-icontheme("pan-down-symbolic");
    color: rgba(255, 255, 255, 0.72);
}}

.prefs-shell.vision-prefs menu {{
    background-color: {t["menu_bg_css"]};
    background-image: none;
    color: {t["text_primary_css"]};
    border: 1px solid {t["control_border_css"]};
    border-radius: 12px;
}}

.prefs-shell.vision-prefs menu menuitem:hover {{
    background-color: rgba(255, 255, 255, 0.14);
}}

.prefs-shell.vision-prefs spinbutton {{
    background-color: {t["control_bg_css"]};
    background-image: linear-gradient(180deg, rgba(255, 255, 255, 0.10) 0%, rgba(255, 255, 255, 0.02) 100%);
    border: 1px solid {t["control_border_css"]};
    border-radius: 11px;
    color: {t["text_primary_css"]};
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.16), 0 2px 6px rgba(0, 0, 0, 0.14);
    min-height: 32px;
}}

.prefs-shell.vision-prefs spinbutton entry,
.prefs-shell.vision-prefs spinbutton entry:focus {{
    background-color: transparent;
    background-image: none;
    border: none;
    border-radius: 0;
    box-shadow: none;
    padding: 4px 10px;
}}

.prefs-shell.vision-prefs spinbutton button {{
    background-color: rgba(255, 255, 255, 0.06);
    background-image: none;
    border: none;
    border-left: 1px solid {t["control_border_css"]};
    box-shadow: none;
    min-width: 30px;
    color: {t["text_primary_css"]};
}}

.prefs-shell.vision-prefs spinbutton button:hover {{
    background-color: {t["control_hover_css"]};
}}

.prefs-shell.vision-prefs scrollbar,
.prefs-shell.vision-prefs scrollbar trough {{
    background-color: transparent;
    background-image: none;
    border: none;
}}

.prefs-shell.vision-prefs scrollbar slider {{
    background-color: rgba(255, 255, 255, 0.22);
    background-image: none;
    border-radius: 999px;
    min-width: 5px;
    margin: 2px;
}}

.prefs-shell.vision-prefs scrollbar slider:hover {{
    background-color: rgba(255, 255, 255, 0.38);
}}

.prefs-shell.vision-prefs checkbutton check {{
    background-color: {t["control_bg_css"]};
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.24);
    border-radius: 6px;
}}

.prefs-shell.vision-prefs checkbutton check:checked {{
    background-color: {t["accent_solid_css"]};
    background-image: none;
    border-color: {t["accent_solid_css"]};
    color: {t["accent_on_ink_css"]};
}}

.prefs-shell.vision-prefs .vision-primary-btn {{
    background-color: {t["accent_solid_css"]};
    background-image: none;
    border: none;
    box-shadow: none;
    border-radius: 999px;
    padding: 6px 16px;
    font-size: 12px;
    font-weight: 700;
    color: {t["accent_on_ink_css"]};
}}

.prefs-shell.vision-prefs .vision-primary-btn:hover {{
    background-color: rgba(255, 255, 255, 0.88);
}}

.prefs-shell.vision-prefs .vision-secondary-btn,
.prefs-shell.vision-prefs .min-chip-btn,
.prefs-shell.vision-prefs .prefs-status-pill {{
    background-color: {t["control_bg_css"]};
    background-image: linear-gradient(180deg, rgba(255, 255, 255, 0.12) 0%, rgba(255, 255, 255, 0.03) 100%);
    border: 1px solid {t["control_border_css"]};
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.18), 0 2px 6px rgba(0, 0, 0, 0.14);
    border-radius: 999px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 600;
    color: {t["text_primary_css"]};
}}

.prefs-shell.vision-prefs .vision-secondary-btn:hover,
.prefs-shell.vision-prefs .min-chip-btn:hover,
.prefs-shell.vision-prefs .prefs-status-pill:hover {{
    background-color: {t["control_hover_css"]};
}}

.prefs-shell.vision-prefs .vision-danger-btn {{
    background-color: rgba(255, 255, 255, 0.08);
    background-image: none;
    border: 1px solid rgba(255, 255, 255, 0.24);
    box-shadow: none;
    border-radius: 999px;
    padding: 6px 14px;
    font-size: 12px;
    font-weight: 600;
    color: {t["text_primary_css"]};
}}

.prefs-shell.vision-prefs .vision-danger-btn:hover {{
    background-color: rgba(255, 255, 255, 0.18);
}}
"""


_VISION_CSS_INSTALLED = False
_FROST_BUF: bytearray | None = None
_FROST_PATTERN: cairo.SurfacePattern | None = None


def _get_frost_pattern() -> cairo.SurfacePattern:
    """Return a cached subtle frosted-glass grain tile for Liquid Glass diffusion."""
    global _FROST_BUF, _FROST_PATTERN
    if _FROST_PATTERN is not None:
        return _FROST_PATTERN
    size = 96
    rng = random.Random(1337)
    _FROST_BUF = bytearray(size * size * 4)
    for idx in range(0, len(_FROST_BUF), 4):
        if rng.random() < 0.35:
            # Ultra-subtle dark-glass micro-grain without white haze
            a = rng.randint(1, 3)
            _FROST_BUF[idx] = a
            _FROST_BUF[idx + 1] = a
            _FROST_BUF[idx + 2] = a
            _FROST_BUF[idx + 3] = a
    surf = cairo.ImageSurface.create_for_data(_FROST_BUF, cairo.FORMAT_ARGB32, size, size)
    pat = cairo.SurfacePattern(surf)
    pat.set_extend(cairo.EXTEND_REPEAT)
    _FROST_PATTERN = pat
    return pat


def _install_vision_css() -> None:
    global _VISION_CSS_INSTALLED
    if _VISION_CSS_INSTALLED:
        return
    screen = Gdk.Screen.get_default()
    if screen is not None:
        provider = Gtk.CssProvider()
        provider.load_from_data(_build_vision_css().encode("utf-8"))
        Gtk.StyleContext.add_provider_for_screen(
            screen, provider, Gtk.STYLE_PROVIDER_PRIORITY_USER
        )
        _VISION_CSS_INSTALLED = True


def _populate_combo(combo: Gtk.ComboBoxText, options: tuple[tuple[str, str], ...], active: str, width: int) -> None:
    combo.set_size_request(width, -1)
    for opt_id, opt_label in options:
        combo.append(opt_id, opt_label)
    if not combo.set_active_id(active) and options:
        combo.set_active_id(options[0][0])


class _VisionBadge(Gtk.DrawingArea):
    """Colorful circular Apple-style icon badge for the visionOS settings sidebar."""

    def __init__(self, kind: str, bg_hex: str, size: int = 24) -> None:
        super().__init__()
        self._kind = kind
        self._rgb = parse_hex_rgb(bg_hex)
        self.set_size_request(size, size)
        self.connect("draw", self._on_draw)

    def _on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        s = float(min(alloc.width, alloc.height))
        cx, cy = alloc.width / 2.0, alloc.height / 2.0
        r = s / 2.0 - 0.5

        cr.set_source_rgb(*self._rgb)
        cr.arc(cx, cy, r, 0, 2 * math.pi)
        cr.fill()

        cr.save()
        cr.translate(cx, cy)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.96)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.set_line_width(1.45)

        if self._kind == "general":
            ri, ro = s * 0.14, s * 0.28
            cr.arc(0, 0, ri, 0, 2 * math.pi)
            cr.stroke()
            for i in range(6):
                a = i * math.pi / 3.0
                cr.move_to(math.cos(a) * (ri + 1.0), math.sin(a) * (ri + 1.0))
                cr.line_to(math.cos(a) * ro, math.sin(a) * ro)
                cr.stroke()
        elif self._kind == "targets":
            cr.arc(0, 0, s * 0.29, 0, 2 * math.pi)
            cr.stroke()
            cr.arc(0, 0, s * 0.12, 0, 2 * math.pi)
            cr.fill()
        elif self._kind == "offdays":
            bw, bh = s * 0.46, s * 0.42
            rounded_rect(cr, -bw / 2.0, -bh / 2.0 + 0.8, bw, bh, 2.0)
            cr.stroke()
            cr.move_to(-bw / 2.0, -bh * 0.10)
            cr.line_to(bw / 2.0, -bh * 0.10)
            cr.stroke()
        elif self._kind == "alerts":
            cr.arc(0, -s * 0.04, s * 0.19, math.pi, 2 * math.pi)
            cr.line_to(s * 0.24, s * 0.16)
            cr.line_to(-s * 0.24, s * 0.16)
            cr.close_path()
            cr.stroke()
            cr.arc(0, s * 0.24, s * 0.06, 0, 2 * math.pi)
            cr.fill()
        elif self._kind == "accounts":
            cr.arc(0, -s * 0.12, s * 0.13, 0, 2 * math.pi)
            cr.fill()
            cr.arc(0, s * 0.26, s * 0.25, math.pi * 1.12, math.pi * 1.88)
            cr.close_path()
            cr.fill()
        elif self._kind == "system":
            cr.arc(0, 0, s * 0.24, -math.pi * 0.30, math.pi * 1.30)
            cr.stroke()
            cr.move_to(0, -s * 0.28)
            cr.line_to(0, -s * 0.04)
            cr.stroke()
        elif self._kind == "about":
            cr.arc(0, -s * 0.17, s * 0.06, 0, 2 * math.pi)
            cr.fill()
            cr.set_line_width(1.8)
            cr.move_to(0, -s * 0.02)
            cr.line_to(0, s * 0.22)
            cr.stroke()
        cr.restore()
        return False


class _SearchGlassIcon(Gtk.DrawingArea):
    """Minimalist magnifying glass icon for the sidebar search bar."""

    def __init__(self, size: int = 15) -> None:
        super().__init__()
        self.set_size_request(size, size)
        self.connect("draw", self._on_draw)

    def _on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        s = float(min(alloc.width, alloc.height))
        cr.translate(alloc.width / 2.0, alloc.height / 2.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.56)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_width(1.5)
        cr.arc(-s * 0.08, -s * 0.08, s * 0.27, 0, 2 * math.pi)
        cr.stroke()
        cr.move_to(s * 0.12, s * 0.12)
        cr.line_to(s * 0.34, s * 0.34)
        cr.stroke()
        return False


class PreferencesWindow(Gtk.Window):
    """Apple visionOS-styled two-pane Settings window with frosted glass and search."""

    def __init__(
        self,
        *,
        config: AppConfig,
        state: DashboardState | None = None,
        ext_active: bool = False,
        on_config_changed: Callable[[AppConfig], None],
        on_sync_now: Callable[[], None],
        on_open_login: Callable[[str], None],
        on_quit: Callable[[], None],
        on_test_idle_alert: Callable[[], None] | None = None,
        on_test_idle_sound: Callable[[], None] | None = None,
        on_stop_idle_alert: Callable[[], None] | None = None,
        on_open_tutorial: Callable[[], None] | None = None,
    ) -> None:
        super().__init__(title="Settings — notch | 1337")
        install_brand_css()
        _install_vision_css()
        self._config = config
        self._state = state
        self._ext_active = ext_active
        self._on_config_changed = on_config_changed
        self._on_sync_now = on_sync_now
        self._on_open_login = on_open_login
        self._on_quit = on_quit
        self._on_test_idle_alert = on_test_idle_alert
        self._on_test_idle_sound = on_test_idle_sound
        self._on_stop_idle_alert = on_stop_idle_alert
        self._on_open_tutorial = on_open_tutorial
        self._syncing_idle_spins = False
        self._rem_rows: list[Gtk.Widget] = []
        self._flash_test_active = False
        self._flash_btn_timer = 0

        self._active_tab = "bar"
        self._last_non_search_tab = "bar"
        self._about_bg_alpha = 0.0
        self._bg_from = 0.0
        self._bg_to = 0.0
        self._bg_start = 0.0
        self._bg_timer = 0
        self._searchable_items: list[tuple[str, str, str, str]] = []

        self.set_default_size(VISION_TOKENS["win_w"], VISION_TOKENS["win_h"])
        self.set_resizable(False)
        self.set_decorated(False)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_app_paintable(True)
        screen = self.get_screen()
        if screen and screen.get_rgba_visual():
            self.set_visual(screen.get_rgba_visual())

        self.get_style_context().add_class("prefs-shell")
        self.get_style_context().add_class("vision-prefs")
        self.connect("draw", self._draw_window_surface)
        self.connect("delete-event", lambda *_: (self.hide(), True)[1])
        self.connect("destroy", self._on_destroy)
        self.connect("key-press-event", self._on_key_press)

        shell = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=0)
        self.add(shell)

        # Left Frosted Sidebar (outer container strictly locked to sidebar_w)
        sidebar_shell = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sidebar_shell.set_size_request(VISION_TOKENS["sidebar_w"], -1)
        sidebar = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        sidebar.set_margin_top(10)
        sidebar.set_margin_bottom(18)
        sidebar.set_margin_start(14)
        sidebar.set_margin_end(14)

        sb_top_slot = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        sb_top_slot.set_size_request(-1, 46)
        search_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        search_box.set_valign(Gtk.Align.CENTER)
        search_box.get_style_context().add_class("vision-search-box")
        search_ico = _SearchGlassIcon(14)
        search_ico.set_valign(Gtk.Align.CENTER)
        self._search_entry = Gtk.Entry()
        self._search_entry.set_placeholder_text("Search")
        self._search_entry.get_style_context().add_class("vision-search-entry")
        self._search_entry.connect("changed", self._on_search_changed)
        search_box.pack_start(search_ico, False, False, 0)
        search_box.pack_start(self._search_entry, True, True, 0)
        sb_top_slot.pack_start(search_box, True, False, 0)
        sidebar.pack_start(sb_top_slot, False, False, 4)

        self._nav_buttons: dict[str, Gtk.Button] = {}
        self._tab_titles: dict[str, str] = {"search": "Search Results"}
        for g_idx, grp in enumerate(_SIDEBAR_GROUPS):
            if g_idx > 0:
                sep = Gtk.Box()
                sep.get_style_context().add_class("vision-sidebar-sep")
                sidebar.pack_start(sep, False, False, 0)
            for key, title, badge_kind, badge_hex in grp:
                self._tab_titles[key] = title
                btn = self._make_nav_btn(key, title, badge_kind, badge_hex)
                self._nav_buttons[key] = btn
                sidebar.pack_start(btn, False, False, 0)

        drag_sb = Gtk.EventBox()
        drag_sb.set_visible_window(False)
        drag_sb.connect("button-press-event", self._on_drag_press)
        sidebar.pack_start(drag_sb, True, True, 0)
        sidebar_shell.pack_start(sidebar, True, True, 0)
        shell.pack_start(sidebar_shell, False, False, 0)

        # Right Content Pane
        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        right.set_margin_bottom(14)

        hdr_ev = Gtk.EventBox()
        hdr_ev.set_visible_window(False)
        hdr_ev.connect("button-press-event", self._on_drag_press)
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        hdr.set_size_request(-1, 56)
        hdr.set_margin_top(4)
        hdr.set_margin_start(20)
        hdr.set_margin_end(20)

        back_btn = Gtk.Button()
        back_btn.set_can_focus(False)
        back_btn.get_style_context().add_class("vision-hdr-circle")
        back_btn.set_valign(Gtk.Align.CENTER)
        back_btn.set_tooltip_text("Back to General")
        back_lbl = Gtk.Label()
        back_lbl.set_markup("<span size='large' weight='bold'>‹</span>")
        back_btn.add(back_lbl)
        back_btn.connect("clicked", self._on_back_clicked)

        self._hdr_title = Gtk.Label(label="General", xalign=0.5)
        self._hdr_title.get_style_context().add_class("vision-hdr-title")
        self._hdr_title.set_valign(Gtk.Align.CENTER)

        close_btn = Gtk.Button()
        close_btn.set_can_focus(False)
        close_btn.get_style_context().add_class("vision-hdr-circle")
        close_btn.set_valign(Gtk.Align.CENTER)
        close_btn.set_tooltip_text("Close Settings")
        close_btn.add(KitGlyph("close", 12))
        close_btn.connect("clicked", lambda *_: self.hide())

        hdr.pack_start(back_btn, False, False, 0)
        hdr.pack_start(self._hdr_title, True, True, 0)
        hdr.pack_end(close_btn, False, False, 0)
        hdr_ev.add(hdr)
        right.pack_start(hdr_ev, False, False, 0)

        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._stack.set_transition_duration(150)
        self._stack.add_named(self._wrap_scroll(self._build_bar_tab()), "bar")
        self._stack.add_named(self._wrap_scroll(self._build_targets_tab()), "targets")
        self._stack.add_named(self._wrap_scroll(self._build_offdays_tab()), "offdays")
        self._stack.add_named(self._wrap_scroll(self._build_alerts_tab()), "alerts")
        self._stack.add_named(self._wrap_scroll(self._build_accounts_tab()), "accounts")
        self._stack.add_named(self._wrap_scroll(self._build_system_tab()), "system")
        self._stack.add_named(self._wrap_scroll(self._build_about_tab()), "about")
        self._stack.add_named(self._wrap_scroll(self._build_search_tab()), "search")
        right.pack_start(self._stack, True, True, 0)

        shell.pack_start(right, True, True, 0)

        self._switch_tab("bar", instant=True)
        self._sync_target_sensitivity()
        self.update_runtime_status(state=self._state, ext_active=self._ext_active)

    @staticmethod
    def _wrap_scroll(child: Gtk.Widget) -> Gtk.ScrolledWindow:
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        sw.set_shadow_type(Gtk.ShadowType.NONE)
        wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        wrap.set_margin_start(20)
        wrap.set_margin_end(20)
        wrap.set_margin_top(2)
        wrap.set_margin_bottom(14)
        wrap.pack_start(child, False, False, 0)
        sw.add(wrap)
        return sw

    def _make_nav_btn(self, key: str, title: str, badge_kind: str, badge_hex: str) -> Gtk.Button:
        btn = Gtk.Button()
        btn.set_can_focus(False)
        btn.get_style_context().add_class("vision-nav-btn")
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        badge = _VisionBadge(badge_kind, badge_hex, size=24)
        badge.set_valign(Gtk.Align.CENTER)
        lbl = Gtk.Label(label=title, xalign=0)
        lbl.set_valign(Gtk.Align.CENTER)
        row.pack_start(badge, False, False, 0)
        row.pack_start(lbl, True, True, 0)
        btn.add(row)
        btn.connect("clicked", lambda *_w, k=key: self._on_nav_clicked(k))
        return btn

    def _on_nav_clicked(self, key: str) -> None:
        if self._search_entry.get_text().strip():
            self._search_entry.set_text("")
        self._switch_tab(key)

    def _on_back_clicked(self, *_args) -> None:
        if self._search_entry.get_text().strip():
            self._search_entry.set_text("")
            self._switch_tab(self._last_non_search_tab)
        elif self._active_tab != "bar":
            self._switch_tab("bar")
        else:
            self.hide()

    def _on_drag_press(self, _w: Gtk.Widget, ev: Gdk.EventButton) -> bool:
        if ev.button == 1:
            self.begin_move_drag(ev.button, int(ev.x_root), int(ev.y_root), ev.time)
            return True
        return False

    def _on_key_press(self, _w: Gtk.Widget, ev: Gdk.EventKey) -> bool:
        if ev.keyval == Gdk.KEY_Escape:
            self.hide()
            return True
        return False

    def _on_destroy(self, *_args) -> None:
        if self._bg_timer:
            GLib.source_remove(self._bg_timer)
            self._bg_timer = 0
        if self._flash_btn_timer:
            GLib.source_remove(self._flash_btn_timer)
            self._flash_btn_timer = 0

    def _draw_window_surface(self, _widget: Gtk.Widget, cr: cairo.Context) -> bool:
        alloc = self.get_allocation()
        w = float(alloc.width)
        h = float(alloc.height)
        if w <= 4 or h <= 4:
            return False

        cr.save()
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(0, 0, 0, 0)
        cr.paint()
        cr.restore()

        r = VISION_TOKENS["radius"]
        sb_w = float(VISION_TOKENS["sidebar_w"])

        cr.save()
        rounded_rect(cr, 0.5, 0.5, w - 1.0, h - 1.0, r)
        cr.clip()

        bg_grad = cairo.LinearGradient(0.0, 0.0, w, h)
        bg_grad.add_color_stop_rgba(0.0, *VISION_TOKENS["glass_top_rgba"])
        bg_grad.add_color_stop_rgba(0.55, *VISION_TOKENS["glass_mid_rgba"])
        bg_grad.add_color_stop_rgba(1.0, *VISION_TOKENS["glass_bot_rgba"])
        cr.set_source(bg_grad)
        cr.paint()

        cr.set_source(_get_frost_pattern())
        cr.paint()

        if self._about_bg_alpha > 0.004:
            paint_profile_mesh(
                cr,
                w,
                h,
                _AUTHOR_LOGIN,
                radius=0.0,
                top_flat=False,
                alpha=self._about_bg_alpha,
                base_black=False,
                stroke_border=False,
            )

        cr.set_source_rgba(*VISION_TOKENS["sidebar_tint_rgba"])
        cr.rectangle(0.0, 0.0, sb_w, h)
        cr.fill()

        # Sidebar glass edge: inner specular rim + subtle crease
        cr.set_line_width(1.0)
        cr.set_source_rgba(*VISION_TOKENS["divider_spec_rgba"])
        cr.move_to(sb_w - 0.5, 0.0)
        cr.line_to(sb_w - 0.5, h)
        cr.stroke()
        cr.set_source_rgba(*VISION_TOKENS["divider_rgba"])
        cr.move_to(sb_w + 0.5, 0.0)
        cr.line_to(sb_w + 0.5, h)
        cr.stroke()

        gw, gh = 104.0, 4.0
        gx = sb_w + (w - sb_w - gw) / 2.0
        gy = h - 10.0
        rounded_rect(cr, gx, gy, gw, gh, 2.0)
        cr.set_source_rgba(*VISION_TOKENS["grabber_rgba"])
        cr.fill()

        cr.restore()

        # Liquid Glass diagonal specular caustic outer rim
        cr.save()
        rounded_rect(cr, 0.75, 0.75, w - 1.5, h - 1.5, r)
        rim_grad = cairo.LinearGradient(0.0, 0.0, w, h)
        rim_grad.add_color_stop_rgba(0.0, *VISION_TOKENS["rim_tl_rgba"])
        rim_grad.add_color_stop_rgba(0.48, *VISION_TOKENS["rim_mid_rgba"])
        rim_grad.add_color_stop_rgba(1.0, *VISION_TOKENS["rim_br_rgba"])
        cr.set_line_width(1.4)
        cr.set_source(rim_grad)
        cr.stroke()
        cr.restore()
        return False

    def _tick_about_bg(self) -> bool:
        elapsed = time.monotonic() - self._bg_start
        t = min(1.0, max(0.0, elapsed / 0.22))
        eased = 1.0 - (1.0 - t) ** 3
        self._about_bg_alpha = self._bg_from + (self._bg_to - self._bg_from) * eased
        self.queue_draw()
        if t >= 1.0:
            self._about_bg_alpha = self._bg_to
            self._bg_timer = 0
            return False
        return True

    def _animate_about_bg(self, target: float, instant: bool = False) -> None:
        if self._bg_timer:
            GLib.source_remove(self._bg_timer)
            self._bg_timer = 0
        if instant:
            self._about_bg_alpha = target
            self.queue_draw()
            return
        if abs(self._about_bg_alpha - target) < 0.005:
            self._about_bg_alpha = target
            return
        self._bg_from = self._about_bg_alpha
        self._bg_to = target
        self._bg_start = time.monotonic()
        self._bg_timer = GLib.timeout_add(16, self._tick_about_bg)

    def _switch_tab(self, name: str, instant: bool = False) -> None:
        self._active_tab = name
        if name != "search":
            self._last_non_search_tab = name
        self._stack.set_visible_child_name(name)
        self._hdr_title.set_text(self._tab_titles.get(name, "Settings"))
        self._animate_about_bg(1.0 if name == "about" else 0.0, instant=instant)
        for key, btn in self._nav_buttons.items():
            ctx = btn.get_style_context()
            if key == name:
                ctx.add_class("active")
            else:
                ctx.remove_class("active")

    def _update(self, **changes) -> None:
        self._config = replace(self._config, **changes)
        self._on_config_changed(self._config)
        self._sync_target_sensitivity()

    def _pill_item(
        self,
        *,
        category: str,
        title: str,
        widget: Gtk.Widget,
        caption: str = "",
        register_search: bool = True,
    ) -> Gtk.Box:
        """Build a visionOS pill row with optional helper caption directly underneath."""
        if register_search:
            self._searchable_items.append((category, self._tab_titles.get(category, ""), title, caption))

        wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        wrap.set_margin_bottom(6)

        pill = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        pill.get_style_context().add_class("vision-pill-row")
        lbl = Gtk.Label(label=title, xalign=0)
        lbl.get_style_context().add_class("vision-row-label")
        lbl.set_valign(Gtk.Align.CENTER)
        widget.set_valign(Gtk.Align.CENTER)
        pill.pack_start(lbl, True, True, 0)
        pill.pack_end(widget, False, False, 0)
        wrap.pack_start(pill, False, False, 0)

        if caption:
            cap = Gtk.Label(label=caption, xalign=0)
            cap.set_line_wrap(True)
            cap.get_style_context().add_class("vision-row-caption")
            wrap.pack_start(cap, False, False, 0)
        return wrap

    def _build_bar_tab(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)

        pos_combo = Gtk.ComboBoxText()
        _populate_combo(pos_combo, _PLACEMENT_OPTIONS, self._config.panel_position, VISION_TOKENS["combo_w"])
        pos_combo.connect("changed", self._on_placement_changed)
        box.pack_start(
            self._pill_item(
                category="bar",
                title="Button Placement",
                widget=pos_combo,
                caption="Center Dynamic Island by default, or inside the top bar near storage.",
            ),
            False,
            False,
            0,
        )

        eta_sw = Gtk.Switch()
        eta_sw.set_active(self._config.show_eta_in_bar)
        eta_sw.connect("notify::active", lambda w, _: self._update(show_eta_in_bar=w.get_active()))
        box.pack_start(
            self._pill_item(
                category="bar",
                title="Show Finish ETA in Top Bar",
                widget=eta_sw,
                caption="Displays your estimated daily completion clock beside the timer.",
            ),
            False,
            False,
            0,
        )

        lang_combo = Gtk.ComboBoxText()
        _populate_combo(lang_combo, _LANGUAGE_OPTIONS, self._config.language, VISION_TOKENS["combo_w"])
        lang_combo.connect("changed", lambda w: self._update(language=w.get_active_id() or "en"))
        box.pack_start(
            self._pill_item(
                category="bar",
                title=tr(self._config.language, "language"),
                widget=lang_combo,
                caption="Controls labels and right-to-left layout across the Notch.",
            ),
            False,
            False,
            0,
        )

        auto_sw = Gtk.Switch()
        auto_sw.set_active(self._config.autostart)
        auto_sw.connect("notify::active", lambda w, _: self._update(autostart=w.get_active()))
        box.pack_start(
            self._pill_item(
                category="bar",
                title=tr(self._config.language, "autostart"),
                widget=auto_sw,
                caption="Starts the background tracker automatically when you log into your session.",
            ),
            False,
            False,
            0,
        )

        sim_sw = Gtk.Switch()
        sim_sw.set_active(self._config.simulate_mode)
        sim_sw.connect("notify::active", lambda w, _: self._update(simulate_mode=w.get_active()))
        box.pack_start(
            self._pill_item(
                category="bar",
                title=tr(self._config.language, "simulate_mode"),
                widget=sim_sw,
                caption="Generates realistic campus session data for testing off-campus.",
            ),
            False,
            False,
            0,
        )

        sc_combo = Gtk.ComboBoxText()
        sc_opts = tuple(
            (bid, f"{blabel} (Default)" if bid == "<Alt>space" else blabel)
            for bid, blabel in SHORTCUT_LABELS.items()
        )
        _populate_combo(sc_combo, sc_opts, self._config.shortcut_binding, VISION_TOKENS["combo_w"])
        sc_combo.connect("changed", lambda w: self._update(shortcut_binding=w.get_active_id() or "<Alt>space"))
        box.pack_start(
            self._pill_item(
                category="bar",
                title="Global Toggle Shortcut",
                widget=sc_combo,
                caption="Keyboard shortcut to open or close the Notch from any window.",
            ),
            False,
            False,
            0,
        )

        tut_btn = Gtk.Button(label="Open Tutorial")
        tut_btn.get_style_context().add_class("vision-secondary-btn")
        tut_btn.connect("clicked", lambda *_: self._on_open_tutorial() if self._on_open_tutorial else None)
        box.pack_start(
            self._pill_item(
                category="bar",
                title="First-Use Guided Setup",
                widget=tut_btn,
                caption="Walk through sign-in, shortcut, and idle reminder setup again.",
            ),
            False,
            False,
            0,
        )

        return box

    def _on_placement_changed(self, combo: Gtk.ComboBoxText) -> None:
        pos = combo.get_active_id() or "center"
        if pos == "bar_right":
            self._update(panel_position="bar_right", bar_offset_x=None)
        else:
            self._update(panel_position=pos, pill_offset_x=None)

    def _on_install_ext(self, _btn: Gtk.Button) -> None:
        path = install_gnome_extension(enable=True)
        if self._ext_active:
            self._ext_lbl.set_text("● Active in GNOME Shell")
        elif path:
            self._ext_lbl.set_text("● Enabled · Re-login to load")
        else:
            self._ext_lbl.set_text("Extension Missing")

    def _build_targets_tab(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)

        mode_combo = Gtk.ComboBoxText()
        _populate_combo(mode_combo, _TARGET_MODE_OPTIONS, self._config.target_mode, VISION_TOKENS["combo_w"])
        mode_combo.connect("changed", lambda w: self._update(target_mode=w.get_active_id() or "auto"))
        box.pack_start(
            self._pill_item(
                category="targets",
                title=tr(self._config.language, "target_mode"),
                widget=mode_combo,
                caption="Automatically distributes remaining period hours across active workdays.",
            ),
            False,
            False,
            0,
        )

        self._period_spin = Gtk.SpinButton.new_with_range(1, 300, 1)
        self._period_spin.set_size_request(VISION_TOKENS["spin_w"], -1)
        self._period_spin.set_value(self._config.period_target_hours)
        self._period_spin.connect(
            "value-changed", lambda w: self._update(period_target_hours=float(w.get_value()))
        )
        self._period_row = self._pill_item(
            category="targets",
            title=tr(self._config.language, "period_target"),
            widget=self._period_spin,
            caption="Total target hours per 7-counted-day Attendo period.",
        )
        box.pack_start(self._period_row, False, False, 0)

        self._daily_spin = Gtk.SpinButton.new_with_range(30, 960, 15)
        self._daily_spin.set_size_request(VISION_TOKENS["spin_w"], -1)
        self._daily_spin.set_value(self._config.manual_daily_minutes)
        self._daily_spin.connect(
            "value-changed", lambda w: self._update(manual_daily_minutes=int(w.get_value()))
        )
        self._daily_row = self._pill_item(
            category="targets",
            title=tr(self._config.language, "daily_target"),
            widget=self._daily_spin,
            caption="Fixed daily goal in minutes when Target Mode is set to Manual.",
        )
        box.pack_start(self._daily_row, False, False, 0)

        sync_spin = Gtk.SpinButton.new_with_range(30, 900, 30)
        sync_spin.set_size_request(VISION_TOKENS["spin_w"], -1)
        sync_spin.set_value(self._config.sync_interval_sec)
        sync_spin.connect(
            "value-changed", lambda w: self._update(sync_interval_sec=int(w.get_value()))
        )
        box.pack_start(
            self._pill_item(
                category="targets",
                title="Auto-Sync Interval (seconds)",
                widget=sync_spin,
                caption="How often Attendo and 42 Intra are refreshed in the background.",
            ),
            False,
            False,
            0,
        )

        return box

    def _build_offdays_tab(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)

        days_pill = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        days_pill.get_style_context().add_class("vision-pill-row")
        d_title = Gtk.Label(label=tr(self._config.language, "off_weekdays"), xalign=0)
        d_title.get_style_context().add_class("vision-row-label")
        days_pill.pack_start(d_title, False, False, 0)

        days_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._day_checks: list[Gtk.CheckButton] = []
        for idx, name in enumerate(WEEKDAYS):
            chk = Gtk.CheckButton(label=name)
            chk.set_active(idx in self._config.off_weekdays)
            chk.connect("toggled", self._on_days_changed)
            days_row.pack_start(chk, True, True, 0)
            self._day_checks.append(chk)
        days_pill.pack_start(days_row, False, False, 0)
        box.pack_start(days_pill, False, False, 4)

        cap = Gtk.Label(
            label="Excluded weekdays are skipped when calculating your daily auto-pacing target.",
            xalign=0,
        )
        cap.set_line_wrap(True)
        cap.get_style_context().add_class("vision-row-caption")
        cap.set_margin_bottom(6)
        box.pack_start(cap, False, False, 0)
        self._searchable_items.append(
            ("offdays", "Off-Days", tr(self._config.language, "off_weekdays"), cap.get_text())
        )

        skip_sw = Gtk.Switch()
        skip_sw.set_active(casablanca_today_iso() in self._config.skipped_dates)
        skip_sw.connect("notify::active", self._on_skip_today)
        box.pack_start(
            self._pill_item(
                category="offdays",
                title=tr(self._config.language, "skip_today"),
                widget=skip_sw,
                caption="Marks today as an explicit day off even if you are logged in.",
            ),
            False,
            False,
            0,
        )
        return box

    def _build_alerts_tab(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)

        rem_sw = Gtk.Switch()
        rem_sw.set_active(self._config.idle_alert_enabled)
        rem_sw.connect("notify::active", lambda w, _: self._update(idle_alert_enabled=w.get_active()))
        box.pack_start(
            self._pill_item(
                category="alerts",
                title="Pre-Lock Screen Flash",
                widget=rem_sw,
                caption="Flashes the screen gently when idle to warn before campus screen lock.",
            ),
            False,
            False,
            0,
        )

        self._rem_rows = []

        idle_mins = self._config.idle_threshold_sec // 60
        idle_secs = self._config.idle_threshold_sec % 60
        dur_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._idle_min_spin = Gtk.SpinButton.new_with_range(0, 60, 1)
        self._idle_min_spin.set_width_chars(3)
        self._idle_min_spin.set_value(idle_mins)
        self._idle_sec_spin = Gtk.SpinButton.new_with_range(0, 59, 5)
        self._idle_sec_spin.set_width_chars(3)
        self._idle_sec_spin.set_value(idle_secs)
        self._idle_min_spin.connect("value-changed", self._on_idle_duration_changed)
        self._idle_sec_spin.connect("value-changed", self._on_idle_duration_changed)
        dur_box.pack_start(self._idle_min_spin, False, False, 0)
        dur_box.pack_start(Gtk.Label(label="m"), False, False, 0)
        dur_box.pack_start(self._idle_sec_spin, False, False, 0)
        dur_box.pack_start(Gtk.Label(label="s"), False, False, 0)
        r_idle = self._pill_item(
            category="alerts",
            title="Idle Time Before Flash",
            widget=dur_box,
            caption="Inactivity duration before the pre-lock screen flash triggers.",
        )
        self._rem_rows.append(r_idle)
        box.pack_start(r_idle, False, False, 0)

        color_btn = Gtk.ColorButton()
        r_c, g_c, b_c = parse_hex_rgb(self._config.idle_color_hex)
        color_btn.set_rgba(Gdk.RGBA(r_c, g_c, b_c, 1.0))
        color_btn.connect("color-set", self._on_idle_color_set)
        r_color = self._pill_item(
            category="alerts",
            title="Flash Screen Color",
            widget=color_btn,
            caption="Color used for the 15-second pre-lock visual warning.",
        )
        self._rem_rows.append(r_color)
        box.pack_start(r_color, False, False, 0)

        snd_sw = Gtk.Switch()
        snd_sw.set_active(self._config.idle_sound_enabled)
        snd_sw.connect("notify::active", lambda w, _: self._update(idle_sound_enabled=w.get_active()))
        r_snd = self._pill_item(
            category="alerts",
            title="Play One-Time Notification Sound",
            widget=snd_sw,
            caption="Plays a single chime alongside the screen flash.",
        )
        self._rem_rows.append(r_snd)
        box.pack_start(r_snd, False, False, 0)

        snd_combo = Gtk.ComboBoxText()
        snd_opts = tuple((pid, pname) for pid, (_path, _icon, pname) in SOUND_PRESETS.items())
        _populate_combo(snd_combo, snd_opts, self._config.idle_sound_preset, VISION_TOKENS["combo_w"])
        snd_combo.connect("changed", lambda w: self._update(idle_sound_preset=w.get_active_id() or "bell"))
        r_preset = self._pill_item(
            category="alerts",
            title="Alert Sound Preset",
            widget=snd_combo,
            caption="Choose the audio chime used for lock reminders.",
        )
        self._rem_rows.append(r_preset)
        box.pack_start(r_preset, False, False, 0)

        test_btns = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._flash_test_btn = Gtk.Button(label="Test 15s Flash")
        self._flash_test_btn.get_style_context().add_class("vision-primary-btn")
        self._flash_test_btn.connect("clicked", self._on_toggle_flash_test)
        test_snd_btn = Gtk.Button(label="Test Sound")
        test_snd_btn.get_style_context().add_class("vision-secondary-btn")
        test_snd_btn.connect(
            "clicked", lambda *_: self._on_test_idle_sound() if self._on_test_idle_sound else None
        )
        test_btns.pack_start(self._flash_test_btn, False, False, 0)
        test_btns.pack_start(test_snd_btn, False, False, 0)
        r_test = self._pill_item(
            category="alerts",
            title="Preview Lock Reminder",
            widget=test_btns,
            caption="Tests the screen flash and notification chime immediately.",
        )
        self._rem_rows.append(r_test)
        box.pack_start(r_test, False, False, 0)

        return box

    def _on_toggle_flash_test(self, _btn: Gtk.Button) -> None:
        if self._flash_test_active:
            self._flash_test_active = False
            if self._flash_btn_timer:
                GLib.source_remove(self._flash_btn_timer)
                self._flash_btn_timer = 0
            self._flash_test_btn.set_label("Test 15s Flash")
            if self._on_stop_idle_alert:
                self._on_stop_idle_alert()
            return
        self._flash_test_active = True
        self._flash_test_btn.set_label("Stop Flash")
        if self._flash_btn_timer:
            GLib.source_remove(self._flash_btn_timer)
        self._flash_btn_timer = GLib.timeout_add_seconds(15, self._reset_flash_test_btn)
        if self._on_test_idle_alert:
            self._on_test_idle_alert()

    def _reset_flash_test_btn(self) -> bool:
        self._flash_test_active = False
        self._flash_btn_timer = 0
        self._flash_test_btn.set_label("Test 15s Flash")
        return False

    def _on_idle_duration_changed(self, _spin: Gtk.SpinButton) -> None:
        if self._syncing_idle_spins:
            return
        mins = int(self._idle_min_spin.get_value())
        secs = int(self._idle_sec_spin.get_value())
        total = max(5, min(3600, mins * 60 + secs))
        if total == 5 and mins == 0 and secs < 5:
            self._syncing_idle_spins = True
            self._idle_sec_spin.set_value(5)
            self._syncing_idle_spins = False
        self._update(idle_threshold_sec=total)

    def _on_idle_color_set(self, btn: Gtk.ColorButton) -> None:
        rgba = btn.get_rgba()
        hx = "#{:02X}{:02X}{:02X}".format(
            max(0, min(255, round(rgba.red * 255))),
            max(0, min(255, round(rgba.green * 255))),
            max(0, min(255, round(rgba.blue * 255))),
        )
        self._update(idle_color_hex=hx)

    def _sync_target_sensitivity(self) -> None:
        is_auto = self._config.target_mode == "auto"
        self._period_row.set_sensitive(is_auto)
        self._period_row.set_opacity(1.0 if is_auto else 0.42)
        self._daily_row.set_sensitive(not is_auto)
        self._daily_row.set_opacity(0.42 if is_auto else 1.0)
        rem_on = self._config.idle_alert_enabled
        for row in self._rem_rows:
            row.set_sensitive(rem_on)
            row.set_opacity(1.0 if rem_on else 0.42)

    def _on_days_changed(self, chk: Gtk.CheckButton) -> None:
        sel = tuple(i for i, c in enumerate(self._day_checks) if c.get_active())
        if len(sel) >= 7:
            chk.set_active(False)
            return
        self._update(off_weekdays=sel)

    def _on_skip_today(self, sw: Gtk.Switch, _p) -> None:
        today_iso = casablanca_today_iso()
        cur = set(self._config.skipped_dates)
        if sw.get_active():
            cur.add(today_iso)
        else:
            cur.discard(today_iso)
        self._update(skipped_dates=tuple(sorted(cur)))

    def _build_accounts_tab(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)

        status_wrap = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        status_wrap.set_margin_bottom(6)
        status_pill = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        status_pill.get_style_context().add_class("vision-pill-row")
        self._intra_status_lbl = Gtk.Label(label="42 Intra: Checking...")
        self._intra_status_lbl.get_style_context().add_class("vision-row-label")
        self._intra_status_lbl.set_xalign(0)
        self._att_status_lbl = Gtk.Label(label="1337 Attendo: Checking...")
        self._att_status_lbl.get_style_context().add_class("vision-row-label")
        self._att_status_lbl.set_xalign(1)
        status_pill.pack_start(self._intra_status_lbl, True, True, 0)
        status_pill.pack_end(self._att_status_lbl, False, False, 0)
        status_wrap.pack_start(status_pill, False, False, 0)
        status_cap = Gtk.Label(
            label="Live portal link status for 42 Intra and 1337 Attendo.",
            xalign=0,
        )
        status_cap.set_line_wrap(True)
        status_cap.get_style_context().add_class("vision-row-caption")
        status_wrap.pack_start(status_cap, False, False, 0)
        box.pack_start(status_wrap, False, False, 0)

        br_combo = Gtk.ComboBoxText()
        _populate_combo(br_combo, _BROWSER_OPTIONS, self._config.browser_preference, VISION_TOKENS["combo_w"])
        br_combo.connect(
            "changed", lambda w: self._update(browser_preference=w.get_active_id() or "auto")
        )
        box.pack_start(
            self._pill_item(
                category="accounts",
                title=tr(self._config.language, "browser_source"),
                widget=br_combo,
                caption="Selects where session cookies are read for Attendo and 42 Intra.",
            ),
            False,
            False,
            0,
        )

        entry = Gtk.Entry()
        entry.set_size_request(VISION_TOKENS["combo_w"], -1)
        entry.set_placeholder_text("Optional 42 login override")
        entry.set_text(self._config.login_override)
        entry.connect("changed", lambda w: self._update(login_override=w.get_text().strip()))
        box.pack_start(
            self._pill_item(
                category="accounts",
                title="42 Login Override",
                widget=entry,
                caption="Leave empty to auto-detect your login from Attendo and loginctl.",
            ),
            False,
            False,
            0,
        )

        login_btn = Gtk.Button(label=tr(self._config.language, "open_login"))
        login_btn.get_style_context().add_class("vision-secondary-btn")
        login_btn.connect("clicked", lambda *_: self._on_open_login("attendo"))
        box.pack_start(
            self._pill_item(
                category="accounts",
                title="Portal Authentication",
                widget=login_btn,
                caption="Opens the built-in WebKit2 sign-in window for Attendo and 42 Intra.",
            ),
            False,
            False,
            0,
        )

        sync_btn = Gtk.Button(label=tr(self._config.language, "sync_now"))
        sync_btn.get_style_context().add_class("vision-primary-btn")
        sync_btn.connect("clicked", lambda *_: self._on_sync_now())
        box.pack_start(
            self._pill_item(
                category="accounts",
                title="Manual Sync",
                widget=sync_btn,
                caption="Immediately fetches the latest period and daily data.",
            ),
            False,
            False,
            0,
        )

        return box

    def _build_system_tab(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)

        self._ext_btn = Gtk.Button()
        self._ext_btn.get_style_context().add_class("prefs-status-pill")
        self._ext_lbl = Gtk.Label(label="Checking...")
        self._ext_btn.add(self._ext_lbl)
        self._ext_btn.connect("clicked", self._on_install_ext)
        box.pack_start(
            self._pill_item(
                category="system",
                title=f"GNOME Extension (v{__version__})",
                widget=self._ext_btn,
                caption="Installs or checks the native GNOME Shell panel indicator.",
            ),
            False,
            False,
            0,
        )

        quit_btn = Gtk.Button(label=tr(self._config.language, "quit"))
        quit_btn.get_style_context().add_class("vision-secondary-btn")
        quit_btn.connect("clicked", lambda *_: self._on_quit())
        box.pack_start(
            self._pill_item(
                category="system",
                title="Stop Running Widget",
                widget=quit_btn,
                caption="Stops the widget process for this session without removing installed files.",
            ),
            False,
            False,
            0,
        )

        uninst_btn = Gtk.Button(label="Uninstall")
        uninst_btn.get_style_context().add_class("vision-danger-btn")
        uninst_btn.connect("clicked", self._on_uninstall_clicked)
        box.pack_start(
            self._pill_item(
                category="system",
                title="Uninstall notch | 1337",
                widget=uninst_btn,
                caption="Removes the systemd service, desktop/extension files, shortcut, and local data.",
            ),
            False,
            False,
            0,
        )
        return box

    def _on_uninstall_clicked(self, _btn: Gtk.Button) -> None:
        dlg = Gtk.MessageDialog(
            transient_for=self,
            modal=True,
            message_type=Gtk.MessageType.WARNING,
            buttons=Gtk.ButtonsType.NONE,
            text=f"Uninstall {APP_DISPLAY_NAME}?",
        )
        dlg.format_secondary_text(
            "This removes the systemd service, desktop/extension files, global shortcut, and local widget data."
        )
        dlg.add_button("Cancel", Gtk.ResponseType.CANCEL)
        rm_btn = dlg.add_button("Uninstall", Gtk.ResponseType.OK)
        rm_btn.get_style_context().add_class("destructive-action")
        resp = dlg.run()
        dlg.destroy()
        if resp == Gtk.ResponseType.OK:
            uninstall_widget(stop_service=False)
            self.hide()
            self._on_quit()

    def _build_search_tab(self) -> Gtk.Box:
        self._search_results_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        return self._search_results_box

    def _on_search_changed(self, entry: Gtk.Entry) -> None:
        q = entry.get_text().strip().lower()
        if not q:
            self._switch_tab(self._last_non_search_tab)
            return

        for child in list(self._search_results_box.get_children()):
            self._search_results_box.remove(child)

        matches = [
            item
            for item in self._searchable_items
            if q in item[2].lower() or q in item[3].lower() or q in item[1].lower()
        ]
        if not matches:
            empty = Gtk.Label(label=f'No settings match "{entry.get_text().strip()}"', xalign=0)
            empty.get_style_context().add_class("vision-row-caption")
            self._search_results_box.pack_start(empty, False, False, 8)
        else:
            for cat_key, cat_title, title, caption in matches:
                open_btn = Gtk.Button(label=cat_title)
                open_btn.get_style_context().add_class("vision-secondary-btn")
                open_btn.connect(
                    "clicked",
                    lambda *_w, ck=cat_key: (self._search_entry.set_text(""), self._switch_tab(ck)),
                )
                row = self._pill_item(
                    category=cat_key,
                    title=title,
                    widget=open_btn,
                    caption=caption,
                    register_search=False,
                )
                self._search_results_box.pack_start(row, False, False, 0)

        self._search_results_box.show_all()
        self._switch_tab("search")

    @staticmethod
    def _open_uri(uri: str) -> None:
        try:
            Gio.AppInfo.launch_default_for_uri(uri, None)
        except GLib.Error:
            pass

    def _about_stat_col(self, icon_kind: str, val: str, subtitle: str) -> tuple[Gtk.Box, Gtk.Label]:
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

    def _build_about_tab(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=16)
        box.get_style_context().add_class("prefs-about-card")

        self._abt_avatar = CircularAvatar(size=64)
        self._abt_avatar.set_halign(Gtk.Align.START)
        self._abt_avatar.set_profile(
            locate_asset("author_avatar.jpg"),
            _AUTHOR_NAME,
            _AUTHOR_LOGIN,
        )
        box.pack_start(self._abt_avatar, False, False, 0)

        name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        name_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self._abt_name = Gtk.Label(label=_AUTHOR_NAME, xalign=0)
        self._abt_name.get_style_context().add_class("notch-profile-name")
        self._abt_handle = Gtk.Label(
            label=f"@{_AUTHOR_LOGIN} · github.com/{_AUTHOR_GITHUB}",
            xalign=0,
        )
        self._abt_handle.get_style_context().add_class("notch-profile-sub")
        name_col.pack_start(self._abt_name, False, False, 0)
        name_col.pack_start(self._abt_handle, False, False, 0)

        acts = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        acts.set_valign(Gtk.Align.CENTER)
        intra_btn = Gtk.Button(label="42 Intra")
        intra_btn.set_valign(Gtk.Align.CENTER)
        intra_btn.get_style_context().add_class("notch-outline-pill")
        intra_btn.connect(
            "clicked",
            lambda *_: self._open_uri(f"https://profile.intra.42.fr/users/{_AUTHOR_LOGIN}"),
        )

        repo_btn = Gtk.Button()
        repo_btn.set_valign(Gtk.Align.CENTER)
        repo_btn.get_style_context().add_class("notch-outline-circle")
        bm = ProfileGlyph("bookmark", 15)
        bm.set_halign(Gtk.Align.CENTER)
        bm.set_valign(Gtk.Align.CENTER)
        repo_btn.add(bm)
        repo_btn.set_tooltip_text(f"Open github.com/{GITHUB_REPO}")
        repo_btn.connect("clicked", lambda *_: self._open_uri(f"https://github.com/{GITHUB_REPO}"))

        acts.pack_start(intra_btn, False, False, 0)
        acts.pack_start(repo_btn, False, False, 0)

        name_row.pack_start(name_col, True, True, 0)
        name_row.pack_end(acts, False, False, 0)
        box.pack_start(name_row, False, False, 0)

        stats_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        stats_row.set_homogeneous(True)
        stats_row.set_margin_top(4)
        stats_row.set_margin_bottom(4)
        self._abt_ver_col = self._about_stat_col("star", f"v{__version__}", APP_DISPLAY_NAME)
        self._abt_intra_col = self._about_stat_col("card", f"@{_AUTHOR_LOGIN}", "42 Intra")
        self._abt_gh_col = self._about_stat_col("campus", f"@{_AUTHOR_GITHUB}", "GitHub Owner")
        stats_row.pack_start(self._abt_ver_col[0], True, True, 0)
        stats_row.pack_start(self._abt_intra_col[0], True, True, 0)
        stats_row.pack_start(self._abt_gh_col[0], True, True, 0)
        box.pack_start(stats_row, False, False, 0)

        cta_btn = Gtk.Button()
        cta_btn.get_style_context().add_class("notch-white-cta")
        cta_btn.connect("clicked", lambda *_: self._open_uri(f"https://github.com/{_AUTHOR_GITHUB}"))

        cta_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        circle = Gtk.Box()
        circle.get_style_context().add_class("notch-black-circle")
        circle.set_size_request(34, 34)
        circle.set_valign(Gtk.Align.CENTER)
        arrow = ProfileGlyph("arrow_right", 16)
        arrow.set_halign(Gtk.Align.CENTER)
        arrow.set_valign(Gtk.Align.CENTER)
        circle.pack_start(arrow, True, True, 0)

        cta_lbl = Gtk.Label(label=f"Open GitHub · @{_AUTHOR_GITHUB}", xalign=0.5)
        cta_lbl.get_style_context().add_class("notch-white-cta-label")

        spacer = Gtk.Box()
        spacer.set_size_request(34, 34)
        spacer.set_valign(Gtk.Align.CENTER)

        cta_inner.pack_start(circle, False, False, 0)
        cta_inner.pack_start(cta_lbl, True, True, 0)
        cta_inner.pack_end(spacer, False, False, 0)
        cta_btn.add(cta_inner)
        box.pack_start(cta_btn, False, False, 0)

        return box

    def update_runtime_status(self, *, state: DashboardState | None, ext_active: bool) -> None:
        self._state = state
        self._ext_active = ext_active

        if ext_active:
            self._ext_lbl.set_text("● Active in GNOME Shell")
        elif is_gnome_extension_enabled():
            self._ext_lbl.set_text("● Enabled · Re-login to load")
        else:
            self._ext_lbl.set_text("● Disabled · Click to enable")

        if state is not None:
            i_txt = "Linked" if state.intra_linked else "Not linked"
            a_txt = "Linked" if state.attendo_linked else "Not linked"
            self._intra_status_lbl.set_text(f"42 Intra: {i_txt}")
            self._att_status_lbl.set_text(f"1337 Attendo: {a_txt}")
