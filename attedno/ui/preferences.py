"""Brand-kit Preferences window matching the Notch obsidian surface & pill tabs."""

from __future__ import annotations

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
)
from ..platform.idle_alert import SOUND_PRESETS, parse_hex_rgb
from ..time_utils import casablanca_today_iso
from .brand_kit import (
    CircularAvatar,
    ProfileGlyph,
    install_brand_css,
    paint_profile_mesh,
)

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


class PreferencesWindow(Gtk.Window):
    """Obsidian Brand-Kit Preferences window with pill tabs and full-window About mesh."""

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
        super().__init__(title="Preferences — notch | 1337")
        install_brand_css()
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
        self._about_bg_alpha = 0.0
        self._bg_from = 0.0
        self._bg_to = 0.0
        self._bg_start = 0.0
        self._bg_timer = 0

        self.set_default_size(490, 565)
        self.set_resizable(False)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.set_app_paintable(True)
        self.get_style_context().add_class("prefs-shell")
        self.connect("draw", self._draw_window_surface)
        self.connect("delete-event", lambda *_: (self.hide(), True)[1])
        self.connect("destroy", self._on_destroy)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        root.set_border_width(18)
        self.add(root)

        # Centered Pill Tab Switcher (matching Notch header)
        seg_wrap = Gtk.Box()
        seg_wrap.set_halign(Gtk.Align.CENTER)
        seg = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=3)
        seg.get_style_context().add_class("kit-seg-pill")
        self._tab_bar = Gtk.Button(label="Top Bar")
        self._tab_tgt = Gtk.Button(label=tr(config.language, "targets"))
        self._tab_acc = Gtk.Button(label=tr(config.language, "accounts"))
        self._tab_abt = Gtk.Button(label="About")
        for b in (self._tab_bar, self._tab_tgt, self._tab_acc, self._tab_abt):
            b.get_style_context().add_class("kit-seg-btn")
            seg.pack_start(b, False, False, 0)
        self._tab_bar.get_style_context().add_class("active")
        self._tab_bar.connect("clicked", lambda *_: self._switch_tab("bar"))
        self._tab_tgt.connect("clicked", lambda *_: self._switch_tab("targets"))
        self._tab_acc.connect("clicked", lambda *_: self._switch_tab("accounts"))
        self._tab_abt.connect("clicked", lambda *_: self._switch_tab("about"))
        seg_wrap.pack_start(seg, False, False, 0)
        root.pack_start(seg_wrap, False, False, 0)

        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self._stack.set_transition_duration(160)
        self._stack.add_named(self._build_bar_tab(), "bar")
        self._stack.add_named(self._build_targets_tab(), "targets")
        self._stack.add_named(self._build_accounts_tab(), "accounts")
        self._stack.add_named(self._build_about_tab(), "about")
        root.pack_start(self._stack, True, True, 0)

        foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        quit_btn = Gtk.Button(label=tr(config.language, "quit"))
        quit_btn.get_style_context().add_class("min-chip-btn")
        quit_btn.connect("clicked", lambda *_: self._on_quit())

        close_btn = Gtk.Button(label=tr(config.language, "done"))
        close_btn.get_style_context().add_class("prefs-btn")
        close_btn.connect("clicked", lambda *_: self.hide())
        foot.pack_start(quit_btn, False, False, 0)
        foot.pack_end(close_btn, False, False, 0)
        root.pack_start(foot, False, False, 0)

        self._sync_target_sensitivity()
        self.update_runtime_status(state=self._state, ext_active=self._ext_active)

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
        if w <= 2 or h <= 2:
            return False
        if self._about_bg_alpha < 0.999:
            cr.set_source_rgb(7 / 255.0, 8 / 255.0, 11 / 255.0)
            cr.paint()
        if self._about_bg_alpha > 0.004:
            seed = getattr(self, "_abt_intra_login", "") or "1imaade"
            paint_profile_mesh(
                cr,
                w,
                h,
                seed,
                radius=0.0,
                top_flat=False,
                alpha=self._about_bg_alpha,
                base_black=False,
                stroke_border=False,
            )
        return False

    def _tick_about_bg(self) -> bool:
        elapsed = time.monotonic() - self._bg_start
        t = min(1.0, max(0.0, elapsed / 0.18))
        eased = 1.0 - (1.0 - t) ** 3
        self._about_bg_alpha = self._bg_from + (self._bg_to - self._bg_from) * eased
        self.queue_draw()
        if t >= 1.0:
            self._about_bg_alpha = self._bg_to
            self._bg_timer = 0
            return False
        return True

    def _animate_about_bg(self, target: float, instant: bool = False) -> None:
        if instant:
            if self._bg_timer:
                GLib.source_remove(self._bg_timer)
                self._bg_timer = 0
            self._about_bg_alpha = target
            self.queue_draw()
            return
        if abs(self._about_bg_alpha - target) < 0.005:
            self._about_bg_alpha = target
            return
        self._bg_from = self._about_bg_alpha
        self._bg_to = target
        self._bg_start = time.monotonic()
        if not self._bg_timer:
            self._bg_timer = GLib.timeout_add(16, self._tick_about_bg)

    def _switch_tab(self, name: str, instant: bool = False) -> None:
        self._active_tab = name
        if instant:
            self._stack.set_transition_duration(0)
        self._stack.set_visible_child_name(name)
        if instant:
            self._stack.set_transition_duration(160)

        shell_ctx = self.get_style_context()
        if name == "about":
            shell_ctx.add_class("about-bg")
            self._animate_about_bg(1.0, instant=instant)
        else:
            shell_ctx.remove_class("about-bg")
            self._animate_about_bg(0.0, instant=instant)

        for btn, key in (
            (self._tab_bar, "bar"),
            (self._tab_tgt, "targets"),
            (self._tab_acc, "accounts"),
            (self._tab_abt, "about"),
        ):
            ctx = btn.get_style_context()
            ctx.remove_class("active")
            if key == name:
                ctx.add_class("active")

    def _row(self, title: str, widget: Gtk.Widget) -> Gtk.Box:
        b = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        lbl = Gtk.Label(label=title, xalign=0)
        lbl.get_style_context().add_class("kit-row-title")
        b.pack_start(lbl, True, True, 0)
        b.pack_end(widget, False, False, 0)
        return b

    def _card(self) -> Gtk.Box:
        c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        c.get_style_context().add_class("prefs-card")
        return c

    def _update(self, **kwargs) -> None:
        self._config = replace(self._config, **kwargs)
        self._sync_target_sensitivity()
        self._on_config_changed(self._config)

    def _build_bar_tab(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card = self._card()

        pos_combo = Gtk.ComboBoxText()
        pos_combo.set_size_request(210, -1)
        pos_combo.append("right", "Near Battery & Icons")
        pos_combo.append("center", "Near Clock & Date")
        pos_combo.set_active_id(self._config.panel_position)
        pos_combo.connect("changed", lambda w: self._update(panel_position=w.get_active_id() or "right"))
        card.pack_start(self._row("Top-Bar Placement", pos_combo), False, False, 0)

        eta_sw = Gtk.Switch()
        eta_sw.set_active(self._config.show_eta_in_bar)
        eta_sw.connect("notify::active", lambda w, _: self._update(show_eta_in_bar=w.get_active()))
        card.pack_start(self._row("Show Finish ETA in Top Bar", eta_sw), False, False, 0)

        lang_combo = Gtk.ComboBoxText()
        lang_combo.set_size_request(210, -1)
        for code, name in (("en", "English"), ("fr", "Français"), ("ar", "العربية (RTL)")):
            lang_combo.append(code, name)
        lang_combo.set_active_id(self._config.language)
        lang_combo.connect("changed", lambda w: self._update(language=w.get_active_id() or "en"))
        card.pack_start(self._row(tr(self._config.language, "language"), lang_combo), False, False, 0)

        auto_sw = Gtk.Switch()
        auto_sw.set_active(self._config.autostart)
        auto_sw.connect("notify::active", lambda w, _: self._update(autostart=w.get_active()))
        card.pack_start(self._row(tr(self._config.language, "autostart"), auto_sw), False, False, 0)

        sim_sw = Gtk.Switch()
        sim_sw.set_active(self._config.simulate_mode)
        sim_sw.connect("notify::active", lambda w, _: self._update(simulate_mode=w.get_active()))
        card.pack_start(self._row(tr(self._config.language, "simulate_mode"), sim_sw), False, False, 0)

        sc_combo = Gtk.ComboBoxText()
        sc_combo.set_size_request(210, -1)
        for bid, blabel in SHORTCUT_LABELS.items():
            sc_combo.append(bid, f"{blabel} (Default)" if bid == "<Alt>space" else blabel)
        sc_combo.set_active_id(self._config.shortcut_binding)
        sc_combo.connect("changed", lambda w: self._update(shortcut_binding=w.get_active_id() or "<Alt>space"))
        card.pack_start(self._row("Global Toggle Shortcut", sc_combo), False, False, 0)

        tut_btn = Gtk.Button(label="Open Tutorial")
        tut_btn.get_style_context().add_class("min-chip-btn")
        tut_btn.connect("clicked", lambda *_: self._on_open_tutorial() if self._on_open_tutorial else None)
        card.pack_start(self._row("First-Use Guided Setup", tut_btn), False, False, 0)

        self._ext_btn = Gtk.Button()
        self._ext_btn.get_style_context().add_class("prefs-status-pill")
        self._ext_lbl = Gtk.Label(label="Checking...")
        self._ext_btn.add(self._ext_lbl)
        self._ext_btn.connect("clicked", self._on_install_ext)
        card.pack_start(self._row(f"GNOME Extension (v{__version__})", self._ext_btn), False, False, 0)

        box.pack_start(card, False, False, 0)
        return box

    def _on_install_ext(self, _btn: Gtk.Button) -> None:
        path = install_gnome_extension(enable=True)
        if self._ext_active:
            self._ext_lbl.set_markup("<span foreground='#34D399'>●</span> Active in GNOME Shell")
        elif path:
            self._ext_lbl.set_markup("<span foreground='#F5B041'>●</span> Enabled · Re-login to load")
        else:
            self._ext_lbl.set_text("Extension Missing")

    def _build_targets_tab(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card = self._card()

        mode_combo = Gtk.ComboBoxText()
        mode_combo.set_size_request(220, -1)
        mode_combo.append("auto", "Auto (Spread across period)")
        mode_combo.append("manual", "Manual fixed daily target")
        mode_combo.set_active_id(self._config.target_mode)
        mode_combo.connect("changed", lambda w: self._update(target_mode=w.get_active_id() or "auto"))
        card.pack_start(self._row(tr(self._config.language, "target_mode"), mode_combo), False, False, 0)

        self._period_spin = Gtk.SpinButton.new_with_range(1, 300, 1)
        self._period_spin.set_value(self._config.period_target_hours)
        self._period_spin.connect(
            "value-changed", lambda w: self._update(period_target_hours=float(w.get_value()))
        )
        self._period_row = self._row(tr(self._config.language, "period_target"), self._period_spin)
        card.pack_start(self._period_row, False, False, 0)

        self._daily_spin = Gtk.SpinButton.new_with_range(30, 960, 15)
        self._daily_spin.set_value(self._config.manual_daily_minutes)
        self._daily_spin.connect(
            "value-changed", lambda w: self._update(manual_daily_minutes=int(w.get_value()))
        )
        self._daily_row = self._row(tr(self._config.language, "daily_target"), self._daily_spin)
        card.pack_start(self._daily_row, False, False, 0)

        days_lbl = Gtk.Label(label=tr(self._config.language, "off_weekdays"), xalign=0)
        days_lbl.get_style_context().add_class("kit-row-title")
        card.pack_start(days_lbl, False, False, 0)

        days_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        self._day_checks: list[Gtk.CheckButton] = []
        for idx, name in enumerate(WEEKDAYS):
            chk = Gtk.CheckButton(label=name)
            chk.set_active(idx in self._config.off_weekdays)
            chk.connect("toggled", self._on_days_changed)
            self._day_checks.append(chk)
            days_row.pack_start(chk, True, True, 0)
        card.pack_start(days_row, False, False, 0)

        today_iso = casablanca_today_iso()
        skip_sw = Gtk.Switch()
        skip_sw.set_active(today_iso in self._config.skipped_dates)
        skip_sw.connect("notify::active", self._on_skip_today)
        card.pack_start(self._row(tr(self._config.language, "skip_today"), skip_sw), False, False, 0)

        box.pack_start(card, False, False, 0)

        rem_card = self._card()
        rem_hdr_ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._flash_test_btn = Gtk.Button(label="Test 15s")
        self._flash_test_btn.get_style_context().add_class("min-chip-btn")
        self._flash_test_btn.set_tooltip_text("Preview 15-second full-screen background flash")
        self._flash_test_btn.connect("clicked", self._on_test_flash_clicked)
        idle_sw = Gtk.Switch()
        idle_sw.set_active(self._config.idle_alert_enabled)
        idle_sw.connect("notify::active", self._on_idle_enabled_toggled)
        rem_hdr_ctrl.pack_start(self._flash_test_btn, False, False, 0)
        rem_hdr_ctrl.pack_start(idle_sw, False, False, 0)
        rem_card.pack_start(self._row("Lock Screen Reminder", rem_hdr_ctrl), False, False, 0)

        mins, secs = divmod(max(5, int(self._config.idle_threshold_sec)), 60)
        thr_ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._idle_min_spin = Gtk.SpinButton.new_with_range(0, 60, 1)
        self._idle_min_spin.set_value(mins)
        self._idle_min_spin.set_width_chars(3)
        self._idle_min_spin.connect("value-changed", self._on_idle_time_changed)
        min_lbl = Gtk.Label(label="min")
        min_lbl.get_style_context().add_class("kit-muted")

        self._idle_sec_spin = Gtk.SpinButton.new_with_range(0, 59, 5)
        self._idle_sec_spin.set_value(secs)
        self._idle_sec_spin.set_width_chars(3)
        self._idle_sec_spin.connect("value-changed", self._on_idle_time_changed)
        sec_lbl = Gtk.Label(label="sec")
        sec_lbl.get_style_context().add_class("kit-muted")

        thr_ctrl.pack_start(self._idle_min_spin, False, False, 0)
        thr_ctrl.pack_start(min_lbl, False, False, 0)
        thr_ctrl.pack_start(self._idle_sec_spin, False, False, 0)
        thr_ctrl.pack_start(sec_lbl, False, False, 0)
        thr_row = self._row("Trigger After", thr_ctrl)
        rem_card.pack_start(thr_row, False, False, 0)

        rgba = Gdk.RGBA()
        r, g, b = parse_hex_rgb(self._config.idle_color_hex)
        rgba.red, rgba.green, rgba.blue, rgba.alpha = r, g, b, 1.0
        color_btn = Gtk.ColorButton.new_with_rgba(rgba)
        color_btn.set_use_alpha(False)
        color_btn.set_title("Full-Screen Flash Color")
        color_btn.connect("color-set", self._on_idle_color_set)
        color_row = self._row("Full-Screen Flash Color", color_btn)
        rem_card.pack_start(color_row, False, False, 0)

        sound_ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        sound_test_btn = Gtk.Button(label="Test")
        sound_test_btn.get_style_context().add_class("min-chip-btn")
        sound_test_btn.set_tooltip_text("Play selected notification sound once")
        sound_test_btn.connect("clicked", self._on_test_sound_clicked)
        sound_combo = Gtk.ComboBoxText()
        sound_combo.set_size_request(142, -1)
        for pid, (_path, _icon, plabel) in SOUND_PRESETS.items():
            sound_combo.append(pid, plabel)
        active_preset = (
            self._config.idle_sound_preset
            if self._config.idle_sound_preset in SOUND_PRESETS
            else "bell"
        )
        sound_combo.set_active_id(active_preset)
        sound_combo.connect(
            "changed", lambda w: self._update(idle_sound_preset=w.get_active_id() or "bell")
        )
        sound_sw = Gtk.Switch()
        sound_sw.set_active(self._config.idle_sound_enabled)
        sound_sw.connect("notify::active", lambda w, _: self._update(idle_sound_enabled=w.get_active()))
        sound_ctrl.pack_start(sound_test_btn, False, False, 0)
        sound_ctrl.pack_start(sound_combo, False, False, 0)
        sound_ctrl.pack_start(sound_sw, False, False, 0)
        sound_row = self._row("Notification Sound", sound_ctrl)
        rem_card.pack_start(sound_row, False, False, 0)

        self._rem_rows = [thr_row, color_row, sound_row]
        box.pack_start(rem_card, False, False, 0)
        return box

    def _reset_flash_test_btn(self) -> bool:
        self._flash_btn_timer = 0
        self._flash_test_active = False
        if getattr(self, "_flash_test_btn", None) is not None:
            self._flash_test_btn.set_label("Test 15s")
        return False

    def _on_test_flash_clicked(self, _btn: Gtk.Button) -> None:
        if self._flash_btn_timer:
            GLib.source_remove(self._flash_btn_timer)
            self._flash_btn_timer = 0
        if self._flash_test_active:
            self._flash_test_active = False
            self._flash_test_btn.set_label("Test 15s")
            if self._on_stop_idle_alert:
                self._on_stop_idle_alert()
            return
        self._flash_test_active = True
        self._flash_test_btn.set_label("Stop")
        if self._on_test_idle_alert:
            self._on_test_idle_alert()
        self._flash_btn_timer = GLib.timeout_add_seconds(15, self._reset_flash_test_btn)

    def _on_test_sound_clicked(self, _btn: Gtk.Button) -> None:
        if self._on_test_idle_sound:
            self._on_test_idle_sound()

    def _on_idle_enabled_toggled(self, sw: Gtk.Switch, _p) -> None:
        enabled = sw.get_active()
        if not enabled and self._flash_test_active:
            if self._flash_btn_timer:
                GLib.source_remove(self._flash_btn_timer)
                self._flash_btn_timer = 0
            self._reset_flash_test_btn()
            if self._on_stop_idle_alert:
                self._on_stop_idle_alert()
        self._update(idle_alert_enabled=enabled)

    def _on_idle_time_changed(self, _spin: Gtk.SpinButton) -> None:
        if self._syncing_idle_spins:
            return
        total = int(self._idle_min_spin.get_value()) * 60 + int(self._idle_sec_spin.get_value())
        if total < 5:
            total = 5
            self._syncing_idle_spins = True
            self._idle_min_spin.set_value(0)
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

    def _on_days_changed(self, _chk: Gtk.CheckButton) -> None:
        sel = tuple(i for i, c in enumerate(self._day_checks) if c.get_active())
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
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        card = self._card()

        self._intra_status_lbl = Gtk.Label(label="42 Intra: Checking...")
        self._intra_status_lbl.set_xalign(0)
        self._att_status_lbl = Gtk.Label(label="1337 Attendo: Checking...")
        self._att_status_lbl.set_xalign(0)
        status_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        status_row.pack_start(self._intra_status_lbl, True, True, 0)
        status_row.pack_end(self._att_status_lbl, False, False, 0)
        card.pack_start(status_row, False, False, 0)

        br_combo = Gtk.ComboBoxText()
        br_combo.set_size_request(248, -1)
        for bid, bname in (
            ("auto", "Auto (Firefox / Chrome / WebKit)"),
            ("firefox", "Firefox / Forks"),
            ("zen", "Zen Browser"),
            ("chrome", "Google Chrome"),
            ("brave", "Brave"),
            ("chromium", "Chromium"),
            ("webkit", "Built-In WebKit Store Only"),
        ):
            br_combo.append(bid, bname)
        br_combo.set_active_id(self._config.browser_preference)
        br_combo.connect(
            "changed", lambda w: self._update(browser_preference=w.get_active_id() or "auto")
        )
        card.pack_start(self._row(tr(self._config.language, "browser_source"), br_combo), False, False, 0)

        entry = Gtk.Entry()
        entry.set_size_request(248, -1)
        entry.set_placeholder_text("Optional 42 login override")
        entry.set_text(self._config.login_override)
        entry.connect("changed", lambda w: self._update(login_override=w.get_text().strip()))
        card.pack_start(self._row("42 Login Override", entry), False, False, 0)

        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        login_btn = Gtk.Button(label=tr(self._config.language, "open_login"))
        login_btn.get_style_context().add_class("min-chip-btn")
        login_btn.connect("clicked", lambda *_: self._on_open_login("attendo"))
        sync_btn = Gtk.Button(label=tr(self._config.language, "sync_now"))
        sync_btn.get_style_context().add_class("prefs-btn")
        sync_btn.connect("clicked", lambda *_: self._on_sync_now())
        row.pack_start(login_btn, True, True, 0)
        row.pack_start(sync_btn, True, True, 0)
        card.pack_start(row, False, False, 0)

        box.pack_start(card, False, False, 0)
        return box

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

        self._abt_intra_login = (
            self._state.username
            if (self._state and self._state.username and not self._config.simulate_mode)
            else (self._config.login_override.strip() or "aait-lac")
        )

        self._abt_avatar = CircularAvatar(size=64)
        self._abt_avatar.set_halign(Gtk.Align.START)
        self._abt_avatar.set_profile(
            self._state.avatar_path if self._state else "",
            "Imad Ait Lachgar",
            self._abt_intra_login,
        )
        box.pack_start(self._abt_avatar, False, False, 0)

        name_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        name_col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self._abt_name = Gtk.Label(label="Imad Ait Lachgar", xalign=0)
        self._abt_name.get_style_context().add_class("notch-profile-name")
        self._abt_handle = Gtk.Label(
            label=f"@{self._abt_intra_login} · github.com/1imaade",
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
            lambda *_: self._open_uri(f"https://profile.intra.42.fr/users/{self._abt_intra_login}"),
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
        self._abt_intra_col = self._about_stat_col("card", f"@{self._abt_intra_login}", "42 Intra")
        self._abt_gh_col = self._about_stat_col("campus", "@1imaade", "GitHub Owner")
        stats_row.pack_start(self._abt_ver_col[0], True, True, 0)
        stats_row.pack_start(self._abt_intra_col[0], True, True, 0)
        stats_row.pack_start(self._abt_gh_col[0], True, True, 0)
        box.pack_start(stats_row, False, False, 0)

        cta_btn = Gtk.Button()
        cta_btn.get_style_context().add_class("notch-white-cta")
        cta_btn.connect("clicked", lambda *_: self._open_uri("https://github.com/1imaade"))

        cta_inner = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        circle = Gtk.Box()
        circle.get_style_context().add_class("notch-black-circle")
        circle.set_size_request(34, 34)
        circle.set_valign(Gtk.Align.CENTER)
        arrow = ProfileGlyph("arrow_right", 16)
        arrow.set_halign(Gtk.Align.CENTER)
        arrow.set_valign(Gtk.Align.CENTER)
        circle.pack_start(arrow, True, True, 0)

        cta_lbl = Gtk.Label(label="Open GitHub · @1imaade", xalign=0.5)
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
            self._ext_lbl.set_markup("<span foreground='#34D399'>●</span> Active in GNOME Shell")
        elif is_gnome_extension_enabled():
            self._ext_lbl.set_markup("<span foreground='#F5B041'>●</span> Enabled · Re-login to load")
        else:
            self._ext_lbl.set_markup("<span foreground='#FF6B35'>●</span> Disabled · Click to enable")

        if state is not None:
            i_dot = "#34D399" if state.intra_linked else "#F5B041"
            i_txt = "Linked" if state.intra_linked else "Not linked"
            a_dot = "#34D399" if state.attendo_linked else "#F5B041"
            a_txt = "Linked" if state.attendo_linked else "Not linked"
            self._intra_status_lbl.set_markup(f"<span foreground='{i_dot}'>●</span> 42 Intra: {i_txt}")
            self._att_status_lbl.set_markup(f"<span foreground='{a_dot}'>●</span> Attendo: {a_txt}")

            login_txt = (
                state.username
                if (state.username and not self._config.simulate_mode)
                else (self._config.login_override.strip() or state.username or "aait-lac")
            )
            self._abt_intra_login = login_txt
            self._abt_avatar.set_profile(state.avatar_path, state.display_name or "Imad Ait Lachgar", login_txt)
            self._abt_handle.set_text(f"@{login_txt} · github.com/1imaade")
            self._abt_intra_col[1].set_text(f"@{login_txt}")
            if self._active_tab == "about":
                self.queue_draw()
