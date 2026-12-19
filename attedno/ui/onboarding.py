"""First-use interactive tutorial & onboarding wizard matching the notch | 1337 Brand Kit."""

from __future__ import annotations

from dataclasses import replace
from typing import Callable

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

from ..models import AppConfig, DashboardState
from ..platform.autostart import SHORTCUT_LABELS, format_shortcut_label, install_global_shortcut
from ..platform.idle_alert import SOUND_PRESETS, parse_hex_rgb
from .brand_kit import draw_1337_logo, install_brand_css

WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
STEPS = [
    ("tour", "Widget Tour"),
    ("shortcut", "Shortcut & Bar"),
    ("targets", "Targets"),
    ("safeguards", "Safeguards"),
    ("ready", "Ready"),
]


class _BrandHeaderLockup(Gtk.DrawingArea):
    """Compact Cairo-drawn 'notch | 1337' lockup using the chamfered school numeral paths."""

    def __init__(self) -> None:
        super().__init__()
        self.set_size_request(156, 28)
        self.connect("draw", self._on_draw)

    def _on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        cr.save()
        cr.select_font_face("Sans", cairo.FontSlant.NORMAL, cairo.FontWeight.BOLD)
        cr.set_font_size(16.0)
        cr.set_source_rgba(1.0, 1.0, 1.0, 0.96)
        ext = cr.text_extents("notch")
        x = 2.0
        y_base = 20.0
        cr.move_to(x, y_base)
        cr.show_text("notch")

        sep_x = x + ext.x_advance + 10.0
        cr.set_source_rgba(1.0, 107 / 255.0, 53 / 255.0, 0.92)
        cr.set_line_width(1.6)
        cr.move_to(sep_x, 5.0)
        cr.line_to(sep_x, 22.0)
        cr.stroke()

        draw_1337_logo(cr, sep_x + 10.0, 4.5, h=17.5, alpha=0.98)
        cr.restore()
        return False


class OnboardingWindow(Gtk.Window):
    """Obsidian Brand-Kit 5-step first-use tutorial and guided setup wizard."""

    def __init__(
        self,
        *,
        config: AppConfig,
        state: DashboardState | None = None,
        on_config_changed: Callable[[AppConfig], None],
        on_open_login: Callable[[str], None],
        on_test_idle_alert: Callable[[], None] | None = None,
        on_test_idle_sound: Callable[[], None] | None = None,
        on_stop_idle_alert: Callable[[], None] | None = None,
        on_complete: Callable[[AppConfig], None],
    ) -> None:
        super().__init__(title="Welcome — notch | 1337")
        install_brand_css()
        self._config = config
        self._state = state
        self._on_config_changed = on_config_changed
        self._on_open_login = on_open_login
        self._on_test_idle_alert = on_test_idle_alert
        self._on_test_idle_sound = on_test_idle_sound
        self._on_stop_idle_alert = on_stop_idle_alert
        self._on_complete = on_complete

        self._step_idx = 0
        self._syncing = False
        self._flash_test_active = False
        self._flash_btn_timer = 0

        self.set_default_size(560, 625)
        self.set_resizable(False)
        self.set_position(Gtk.WindowPosition.CENTER)
        self.get_style_context().add_class("prefs-shell")
        self.connect("delete-event", self._on_skip_clicked)
        self.connect("destroy", self._on_destroy)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        root.set_border_width(20)
        self.add(root)

        # Header bar: brand lockup + step dots + Skip button
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        hdr.pack_start(_BrandHeaderLockup(), False, False, 0)

        dots_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=5)
        dots_box.set_halign(Gtk.Align.CENTER)
        dots_box.set_valign(Gtk.Align.CENTER)
        self._dots: list[Gtk.Box] = []
        for _ in STEPS:
            d = Gtk.Box()
            d.get_style_context().add_class("onb-dot")
            d.set_valign(Gtk.Align.CENTER)
            self._dots.append(d)
            dots_box.pack_start(d, False, False, 0)

        self._step_lbl = Gtk.Label(label="1 / 5")
        self._step_lbl.get_style_context().add_class("kit-muted")
        self._step_lbl.set_valign(Gtk.Align.CENTER)

        right_hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        right_hdr.pack_start(dots_box, False, False, 0)
        right_hdr.pack_start(self._step_lbl, False, False, 0)
        skip_btn = Gtk.Button(label="Skip")
        skip_btn.get_style_context().add_class("min-chip-btn")
        skip_btn.connect("clicked", self._on_skip_clicked)
        right_hdr.pack_start(skip_btn, False, False, 0)
        hdr.pack_end(right_hdr, False, False, 0)
        root.pack_start(hdr, False, False, 0)

        # Sliding Stack of 5 pages
        self._stack = Gtk.Stack()
        self._stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self._stack.set_transition_duration(220)
        self._stack.set_hhomogeneous(True)
        self._stack.set_vhomogeneous(False)

        self._stack.add_named(self._build_tour_page(), "tour")
        self._stack.add_named(self._build_shortcut_page(), "shortcut")
        self._stack.add_named(self._build_targets_page(), "targets")
        self._stack.add_named(self._build_safeguards_page(), "safeguards")
        self._stack.add_named(self._build_ready_page(), "ready")
        root.pack_start(self._stack, True, True, 0)

        # Footer Navigation
        foot = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        self._back_btn = Gtk.Button(label="Back")
        self._back_btn.get_style_context().add_class("min-chip-btn")
        self._back_btn.connect("clicked", self._on_back)

        self._next_btn = Gtk.Button(label="Next →")
        self._next_btn.get_style_context().add_class("prefs-btn")
        self._next_btn.connect("clicked", self._on_next)

        foot.pack_start(self._back_btn, False, False, 0)
        foot.pack_end(self._next_btn, False, False, 0)
        root.pack_start(foot, False, False, 0)

        self._sync_ui_state()
        self.go_to_step(0, instant=True)

    def _on_destroy(self, *_args) -> None:
        if self._flash_btn_timer:
            GLib.source_remove(self._flash_btn_timer)
            self._flash_btn_timer = 0

    def _card(self) -> Gtk.Box:
        c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=10)
        c.get_style_context().add_class("prefs-card")
        return c

    def _row(self, title: str, widget: Gtk.Widget) -> Gtk.Box:
        b = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        lbl = Gtk.Label(label=title, xalign=0)
        lbl.get_style_context().add_class("kit-row-title")
        b.pack_start(lbl, True, True, 0)
        b.pack_end(widget, False, False, 0)
        return b

    def _feature_row(self, tag: str, title: str, desc: str) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        row.get_style_context().add_class("onb-feature-row")

        badge = Gtk.Label(label=tag)
        badge.get_style_context().add_class("prefs-status-pill")
        badge.set_size_request(86, -1)
        badge.set_valign(Gtk.Align.CENTER)

        col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        t_lbl = Gtk.Label(label=title, xalign=0)
        t_lbl.get_style_context().add_class("kit-row-title")
        d_lbl = Gtk.Label(label=desc, xalign=0)
        d_lbl.set_line_wrap(True)
        d_lbl.get_style_context().add_class("kit-row-sub")
        col.pack_start(t_lbl, False, False, 0)
        col.pack_start(d_lbl, False, False, 0)

        row.pack_start(badge, False, False, 0)
        row.pack_start(col, True, True, 0)
        return row

    def _title_block(self, title: str, subtitle: str) -> Gtk.Box:
        b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
        t = Gtk.Label(label=title, xalign=0)
        t.get_style_context().add_class("onb-title")
        s = Gtk.Label(label=subtitle, xalign=0)
        s.set_line_wrap(True)
        s.get_style_context().add_class("onb-subtitle")
        b.pack_start(t, False, False, 0)
        b.pack_start(s, False, False, 0)
        return b

    def _update(self, **kwargs) -> None:
        self._config = replace(self._config, **kwargs)
        if "shortcut_binding" in kwargs:
            install_global_shortcut(self._config.shortcut_binding)
        self._sync_ui_state()
        self._on_config_changed(self._config)

    # ── Page 1: Complete Widget Tour ────────────────────────────────────────────
    def _build_tour_page(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.pack_start(
            self._title_block(
                "Everything Inside notch | 1337",
                "Your live 42 & 1337 Attendo logtime tracker living natively in the GNOME Top Bar.",
            ),
            False,
            False,
            0,
        )

        items = [
            ("Top Bar", "Live Pill & Edge Peek", "Net time, progress ring & finish ETA near Battery or Clock. Hover screen top edge to peek."),
            ("Today", "Active Session & Pace", "Excludes screen-lock breaks automatically with a 24-tick daily pace bar & +1h Attendo countdown."),
            ("Week", "7-Day Period & Off-Days", "See all 7 period days at a glance and click any day tile to mark/unmark an Off-Day."),
            ("Stats", "Dual Rings & Credited Hours", "Compare Period % vs. Today % alongside Period Net, Credited, and Remaining hours."),
            ("Sessions", "Workstation Session Log", "Audit every session host, active duration, and subtracted lock breaks."),
            ("Profile", "42 Intra Student Card", "Displays your Intra photo, level, cohort promo, and campus with unique adaptive mesh art."),
        ]
        list_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=7)
        for tag, title, desc in items:
            list_box.pack_start(self._feature_row(tag, title, desc), False, False, 0)
        box.pack_start(list_box, False, False, 0)
        return box

    # ── Page 2: Global Shortcut & Top-Bar Controls ──────────────────────────────
    def _build_shortcut_page(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.pack_start(
            self._title_block(
                "Summon Anywhere with Alt + Space",
                "Use the global shortcut or mouse hover to open and close the Notch without switching windows.",
            ),
            False,
            False,
            0,
        )

        hero_card = self._card()
        cap_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        cap_row.set_halign(Gtk.Align.CENTER)
        self._key_mod_lbl = Gtk.Label(label="Alt")
        self._key_mod_lbl.get_style_context().add_class("onb-keycap")
        plus_lbl = Gtk.Label(label="+")
        plus_lbl.get_style_context().add_class("kit-muted")
        space_lbl = Gtk.Label(label="Space")
        space_lbl.get_style_context().add_class("onb-keycap")
        cap_row.pack_start(self._key_mod_lbl, False, False, 0)
        cap_row.pack_start(plus_lbl, False, False, 0)
        cap_row.pack_start(space_lbl, False, False, 0)
        hero_card.pack_start(cap_row, False, False, 4)

        sc_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        sc_row.set_halign(Gtk.Align.CENTER)
        self._shortcut_btns: dict[str, Gtk.Button] = {}
        for binding, label in SHORTCUT_LABELS.items():
            btn = Gtk.Button(label=f"{label} (Default)" if binding == "<Alt>space" else label)
            btn.get_style_context().add_class("onb-choice")
            btn.connect("clicked", lambda _w, b=binding: self._update(shortcut_binding=b))
            self._shortcut_btns[binding] = btn
            sc_row.pack_start(btn, False, False, 0)
        hero_card.pack_start(sc_row, False, False, 0)
        box.pack_start(hero_card, False, False, 0)

        bar_card = self._card()
        pos_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._pos_btns: dict[str, Gtk.Button] = {}
        for pid, plabel in (("center", "Center (Default)"), ("bar_right", "Inside Top Bar")):
            btn = Gtk.Button(label=plabel)
            btn.get_style_context().add_class("onb-choice")
            btn.connect("clicked", lambda _w, p=pid: self._update(panel_position=p))
            self._pos_btns[pid] = btn
            pos_row.pack_start(btn, False, False, 0)
        bar_card.pack_start(self._row("Top-Bar Placement", pos_row), False, False, 0)

        eta_sw = Gtk.Switch()
        eta_sw.set_active(self._config.show_eta_in_bar)
        eta_sw.connect("notify::active", lambda w, _: self._update(show_eta_in_bar=w.get_active()))
        bar_card.pack_start(self._row("Show Finish ETA in Top Bar", eta_sw), False, False, 0)

        auto_sw = Gtk.Switch()
        auto_sw.set_active(self._config.autostart)
        auto_sw.connect("notify::active", lambda w, _: self._update(autostart=w.get_active()))
        bar_card.pack_start(self._row("Start Automatically on Login", auto_sw), False, False, 0)
        box.pack_start(bar_card, False, False, 0)

        tips_card = self._card()
        tips_card.pack_start(
            self._feature_row("Hover Top", "Quick Peek Strip", "Touch the top screen edge or pill for compact progress & ETA."),
            False,
            False,
            0,
        )
        tips_card.pack_start(
            self._feature_row("Click / Esc", "Instant Expand & Close", "Press your shortcut or click outside anytime to dismiss."),
            False,
            False,
            0,
        )
        box.pack_start(tips_card, False, False, 0)
        return box

    # ── Page 3: Month / Period Target & Off-Days ────────────────────────────────
    def _build_targets_page(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.pack_start(
            self._title_block(
                "Set Your Monthly or Period Target",
                "Tell notch | 1337 how many hours you aim to log and which weekdays you take off.",
            ),
            False,
            False,
            0,
        )

        mode_card = self._card()
        mode_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._mode_btns: dict[str, Gtk.Button] = {}
        for mid, mlabel in (("auto", "Auto Spread"), ("manual", "Manual Daily")):
            btn = Gtk.Button(label=mlabel)
            btn.get_style_context().add_class("onb-choice")
            btn.connect("clicked", lambda _w, m=mid: self._update(target_mode=m))
            self._mode_btns[mid] = btn
            mode_row.pack_start(btn, False, False, 0)
        mode_card.pack_start(self._row("How should daily goals pace?", mode_row), False, False, 0)

        self._period_spin = Gtk.SpinButton.new_with_range(1, 300, 1)
        self._period_spin.set_value(self._config.period_target_hours)
        self._period_spin.connect("value-changed", self._on_period_spin_changed)
        self._period_row = self._row("Target of Period / Month (hours)", self._period_spin)
        mode_card.pack_start(self._period_row, False, False, 0)

        preset_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._period_chips: dict[float, Gtk.Button] = {}
        for hrs, plabel in (
            (30.0, "30h · Week"),
            (120.0, "120h · Month"),
            (140.0, "140h · Month"),
            (160.0, "160h · Intensive"),
        ):
            btn = Gtk.Button(label=plabel)
            btn.get_style_context().add_class("onb-choice")
            btn.connect("clicked", lambda _w, h=hrs: self._pick_period_preset(h))
            self._period_chips[hrs] = btn
            preset_row.pack_start(btn, True, True, 0)
        self._period_presets_row = preset_row
        mode_card.pack_start(preset_row, False, False, 0)

        self._daily_spin = Gtk.SpinButton.new_with_range(30, 960, 15)
        self._daily_spin.set_value(self._config.manual_daily_minutes)
        self._daily_spin.connect(
            "value-changed", lambda w: self._update(manual_daily_minutes=int(w.get_value()))
        )
        self._daily_row = self._row("Manual Daily Target (minutes)", self._daily_spin)
        mode_card.pack_start(self._daily_row, False, False, 0)
        box.pack_start(mode_card, False, False, 0)

        days_card = self._card()
        d_hdr = Gtk.Label(label="Which days are your weekly Off-Days? (Skipped in daily pacing)", xalign=0)
        d_hdr.get_style_context().add_class("kit-row-title")
        days_card.pack_start(d_hdr, False, False, 0)

        days_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._day_btns: list[Gtk.Button] = []
        for idx, name in enumerate(WEEKDAYS):
            btn = Gtk.Button(label=name)
            btn.get_style_context().add_class("onb-choice")
            btn.connect("clicked", lambda _w, i=idx: self._toggle_weekday(i))
            self._day_btns.append(btn)
            days_row.pack_start(btn, True, True, 0)
        days_card.pack_start(days_row, False, False, 0)

        note = Gtk.Label(
            label="Note: When 1337 Attendo is linked, its active weekly goal overrides automatically.",
            xalign=0,
        )
        note.set_line_wrap(True)
        note.get_style_context().add_class("kit-row-sub")
        days_card.pack_start(note, False, False, 0)
        box.pack_start(days_card, False, False, 0)
        return box

    def _pick_period_preset(self, hrs: float) -> None:
        self._syncing = True
        self._period_spin.set_value(hrs)
        self._syncing = False
        self._update(target_mode="auto", period_target_hours=float(hrs))

    def _on_period_spin_changed(self, spin: Gtk.SpinButton) -> None:
        if not self._syncing:
            self._update(period_target_hours=float(spin.get_value()))

    def _toggle_weekday(self, idx: int) -> None:
        cur = set(self._config.off_weekdays)
        if idx in cur:
            cur.discard(idx)
        else:
            cur.add(idx)
        self._update(off_weekdays=tuple(sorted(cur)))

    # ── Page 4: Lock Screen Reminder & Accounts ─────────────────────────────────
    def _build_safeguards_page(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.pack_start(
            self._title_block(
                "Auto-Lock Guard & Portal Sync",
                "Avoid lost campus logtime with a 15-second flash before lock, and connect Intra & Attendo.",
            ),
            False,
            False,
            0,
        )

        rem_card = self._card()
        hdr_ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        self._flash_btn = Gtk.Button(label="Test 15s")
        self._flash_btn.get_style_context().add_class("min-chip-btn")
        self._flash_btn.connect("clicked", self._on_test_flash_clicked)
        idle_sw = Gtk.Switch()
        idle_sw.set_active(self._config.idle_alert_enabled)
        idle_sw.connect("notify::active", lambda w, _: self._update(idle_alert_enabled=w.get_active()))
        hdr_ctrl.pack_start(self._flash_btn, False, False, 0)
        hdr_ctrl.pack_start(idle_sw, False, False, 0)
        rem_card.pack_start(self._row("Lock Screen Reminder (15s Flash)", hdr_ctrl), False, False, 0)

        mins, secs = divmod(max(5, int(self._config.idle_threshold_sec)), 60)
        thr_ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self._idle_min_spin = Gtk.SpinButton.new_with_range(0, 60, 1)
        self._idle_min_spin.set_value(mins)
        self._idle_min_spin.set_width_chars(3)
        self._idle_min_spin.connect("value-changed", self._on_idle_time_changed)
        self._idle_sec_spin = Gtk.SpinButton.new_with_range(0, 59, 5)
        self._idle_sec_spin.set_value(secs)
        self._idle_sec_spin.set_width_chars(3)
        self._idle_sec_spin.connect("value-changed", self._on_idle_time_changed)
        thr_ctrl.pack_start(self._idle_min_spin, False, False, 0)
        thr_ctrl.pack_start(Gtk.Label(label="min"), False, False, 0)
        thr_ctrl.pack_start(self._idle_sec_spin, False, False, 0)
        thr_ctrl.pack_start(Gtk.Label(label="sec"), False, False, 0)
        rem_card.pack_start(self._row("Remind After Inactivity", thr_ctrl), False, False, 0)

        sound_ctrl = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        s_test = Gtk.Button(label="Test")
        s_test.get_style_context().add_class("min-chip-btn")
        s_test.connect("clicked", lambda *_: self._on_test_idle_sound() if self._on_test_idle_sound else None)
        s_combo = Gtk.ComboBoxText()
        s_combo.set_size_request(140, -1)
        for pid, (_p, _i, plabel) in SOUND_PRESETS.items():
            s_combo.append(pid, plabel)
        s_combo.set_active_id(
            self._config.idle_sound_preset if self._config.idle_sound_preset in SOUND_PRESETS else "soft_chime"
        )
        s_combo.connect("changed", lambda w: self._update(idle_sound_preset=w.get_active_id() or "soft_chime"))
        s_sw = Gtk.Switch()
        s_sw.set_active(self._config.idle_sound_enabled)
        s_sw.connect("notify::active", lambda w, _: self._update(idle_sound_enabled=w.get_active()))
        sound_ctrl.pack_start(s_test, False, False, 0)
        sound_ctrl.pack_start(s_combo, False, False, 0)
        sound_ctrl.pack_start(s_sw, False, False, 0)
        rem_card.pack_start(self._row("Notification Sound (Once)", sound_ctrl), False, False, 0)

        rgba = Gdk.RGBA()
        rgba.red, rgba.green, rgba.blue = parse_hex_rgb(self._config.idle_color_hex)
        rgba.alpha = 1.0
        c_btn = Gtk.ColorButton.new_with_rgba(rgba)
        c_btn.set_use_alpha(False)
        c_btn.connect("color-set", self._on_color_set)
        rem_card.pack_start(self._row("Full-Screen Flash Color", c_btn), False, False, 0)
        box.pack_start(rem_card, False, False, 0)

        acc_card = self._card()
        br_combo = Gtk.ComboBoxText()
        br_combo.set_size_request(210, -1)
        for bid, bname in (
            ("auto", "Auto (Firefox / Chrome / WebKit)"),
            ("firefox", "Firefox / Forks"),
            ("zen", "Zen Browser"),
            ("chrome", "Google Chrome"),
            ("brave", "Brave"),
            ("webkit", "Built-In WebKit Store Only"),
        ):
            br_combo.append(bid, bname)
        br_combo.set_active_id(self._config.browser_preference)
        br_combo.connect("changed", lambda w: self._update(browser_preference=w.get_active_id() or "auto"))
        acc_card.pack_start(self._row("Browser Session Source", br_combo), False, False, 0)

        links_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        intra_btn = Gtk.Button(label="Sign in: 42 Intra")
        intra_btn.get_style_context().add_class("min-chip-btn")
        intra_btn.connect("clicked", lambda *_: self._on_open_login("intra"))
        att_btn = Gtk.Button(label="Sign in: 1337 Attendo")
        att_btn.get_style_context().add_class("min-chip-btn")
        att_btn.connect("clicked", lambda *_: self._on_open_login("attendo"))
        links_row.pack_start(intra_btn, True, True, 0)
        links_row.pack_start(att_btn, True, True, 0)
        acc_card.pack_start(links_row, False, False, 0)
        box.pack_start(acc_card, False, False, 0)
        return box

    def _on_idle_time_changed(self, _spin: Gtk.SpinButton) -> None:
        if self._syncing:
            return
        total = int(self._idle_min_spin.get_value()) * 60 + int(self._idle_sec_spin.get_value())
        if total < 5:
            total = 5
            self._syncing = True
            self._idle_min_spin.set_value(0)
            self._idle_sec_spin.set_value(5)
            self._syncing = False
        self._update(idle_threshold_sec=total)

    def _on_color_set(self, btn: Gtk.ColorButton) -> None:
        rgba = btn.get_rgba()
        hx = "#{:02X}{:02X}{:02X}".format(
            max(0, min(255, round(rgba.red * 255))),
            max(0, min(255, round(rgba.green * 255))),
            max(0, min(255, round(rgba.blue * 255))),
        )
        self._update(idle_color_hex=hx)

    def _reset_flash_btn(self) -> bool:
        self._flash_btn_timer = 0
        self._flash_test_active = False
        if getattr(self, "_flash_btn", None) is not None:
            self._flash_btn.set_label("Test 15s")
        return False

    def _on_test_flash_clicked(self, _btn: Gtk.Button) -> None:
        if self._flash_btn_timer:
            GLib.source_remove(self._flash_btn_timer)
            self._flash_btn_timer = 0
        if self._flash_test_active:
            self._flash_test_active = False
            self._flash_btn.set_label("Test 15s")
            if self._on_stop_idle_alert:
                self._on_stop_idle_alert()
            return
        self._flash_test_active = True
        self._flash_btn.set_label("Stop")
        if self._on_test_idle_alert:
            self._on_test_idle_alert()
        self._flash_btn_timer = GLib.timeout_add_seconds(15, self._reset_flash_btn)

    # ── Page 5: Summary & Launch ────────────────────────────────────────────────
    def _build_ready_page(self) -> Gtk.Box:
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        box.pack_start(
            self._title_block(
                "You're Ready to Track",
                "Everything is configured and saved. Review your setup below and launch notch | 1337.",
            ),
            False,
            False,
            0,
        )

        card = self._card()
        self._sum_shortcut = self._feature_row("Shortcut", "Global Toggle", "Alt + Space")
        self._sum_bar = self._feature_row("Top Bar", "Panel Position & ETA", "")
        self._sum_goal = self._feature_row("Target", "Pacing & Off-Days", "")
        self._sum_guard = self._feature_row("Lock Guard", "15s Screen Flash & Sound", "")
        self._sum_sync = self._feature_row("Portals", "42 Intra & Attendo", "")
        for row in (
            self._sum_shortcut,
            self._sum_bar,
            self._sum_goal,
            self._sum_guard,
            self._sum_sync,
        ):
            card.pack_start(row, False, False, 0)
        box.pack_start(card, False, False, 0)

        sim_card = self._card()
        sim_sw = Gtk.Switch()
        sim_sw.set_active(self._config.simulate_mode)
        sim_sw.connect("notify::active", lambda w, _: self._update(simulate_mode=w.get_active()))
        sim_card.pack_start(self._row("Preview with Demo Data (Simulated Session)", sim_sw), False, False, 0)
        box.pack_start(sim_card, False, False, 0)
        return box

    @staticmethod
    def _set_feature_desc(row: Gtk.Box, text: str) -> None:
        children = row.get_children()
        if len(children) >= 2 and isinstance(children[1], Gtk.Box):
            sub_children = children[1].get_children()
            if len(sub_children) >= 2 and isinstance(sub_children[1], Gtk.Label):
                sub_children[1].set_text(text)

    def _sync_ui_state(self) -> None:
        cfg = self._config
        sc_label = format_shortcut_label(cfg.shortcut_binding)
        self._key_mod_lbl.set_text(sc_label.split("+")[0].strip())

        for b, btn in self._shortcut_btns.items():
            ctx = btn.get_style_context()
            ctx.add_class("active") if cfg.shortcut_binding == b else ctx.remove_class("active")

        for p, btn in self._pos_btns.items():
            ctx = btn.get_style_context()
            ctx.add_class("active") if cfg.panel_position == p else ctx.remove_class("active")

        for m, btn in self._mode_btns.items():
            ctx = btn.get_style_context()
            ctx.add_class("active") if cfg.target_mode == m else ctx.remove_class("active")

        is_auto = cfg.target_mode == "auto"
        self._period_row.set_sensitive(is_auto)
        self._period_row.set_opacity(1.0 if is_auto else 0.42)
        self._period_presets_row.set_sensitive(is_auto)
        self._period_presets_row.set_opacity(1.0 if is_auto else 0.42)
        self._daily_row.set_sensitive(not is_auto)
        self._daily_row.set_opacity(0.42 if is_auto else 1.0)

        for hrs, btn in self._period_chips.items():
            ctx = btn.get_style_context()
            ctx.add_class("active") if abs(cfg.period_target_hours - hrs) < 0.5 else ctx.remove_class("active")

        for i, btn in enumerate(self._day_btns):
            ctx = btn.get_style_context()
            ctx.add_class("active") if i in cfg.off_weekdays else ctx.remove_class("active")

        # Update summary strings
        self._set_feature_desc(self._sum_shortcut, f"Press {sc_label} anywhere to open or close the Notch.")
        pos_txt = (
            "Inside Top Bar (Near Storage)"
            if cfg.panel_position == "bar_right"
            else "Center (Dynamic Island)"
        )
        eta_txt = "Finish ETA shown" if cfg.show_eta_in_bar else "Compact timer only"
        self._set_feature_desc(self._sum_bar, f"{pos_txt} · {eta_txt}")

        off_names = ", ".join(WEEKDAYS[i] for i in cfg.off_weekdays) or "None"
        if cfg.target_mode == "auto":
            goal_txt = f"Auto Spread · {int(cfg.period_target_hours)}h target · Off: {off_names}"
        else:
            goal_txt = f"Manual · {cfg.manual_daily_minutes}m / day · Off: {off_names}"
        self._set_feature_desc(self._sum_goal, goal_txt)

        if cfg.idle_alert_enabled:
            m, s = divmod(cfg.idle_threshold_sec, 60)
            s_lbl = SOUND_PRESETS.get(cfg.idle_sound_preset, SOUND_PRESETS["soft_chime"])[2]
            snd = f" + {s_lbl}" if cfg.idle_sound_enabled else " (Muted)"
            self._set_feature_desc(self._sum_guard, f"After {m}m {s:02d}s -> 15s {cfg.idle_color_hex} flash{snd}")
        else:
            self._set_feature_desc(self._sum_guard, "Disabled (enable anytime in Preferences → Targets)")

        st = self._state
        if st:
            i_txt = "Linked" if st.intra_linked else "Not linked"
            a_txt = "Linked" if st.attendo_linked else "Not linked"
            self._set_feature_desc(self._sum_sync, f"42 Intra: {i_txt} · Attendo: {a_txt}")
        else:
            self._set_feature_desc(self._sum_sync, f"Source: {cfg.browser_preference} browser cookies")

    def go_to_step(self, idx: int, instant: bool = False) -> None:
        self._step_idx = max(0, min(len(STEPS) - 1, idx))
        name, _title = STEPS[self._step_idx]
        if instant:
            self._stack.set_transition_duration(0)
        self._stack.set_visible_child_name(name)
        if instant:
            self._stack.set_transition_duration(220)

        for i, dot in enumerate(self._dots):
            ctx = dot.get_style_context()
            ctx.add_class("active") if i == self._step_idx else ctx.remove_class("active")
        self._step_lbl.set_text(f"{self._step_idx + 1} / {len(STEPS)}")
        self._back_btn.set_sensitive(self._step_idx > 0)
        self._back_btn.set_opacity(1.0 if self._step_idx > 0 else 0.35)
        self._next_btn.set_label("Finish & Launch" if self._step_idx == len(STEPS) - 1 else "Next →")
        self._sync_ui_state()

    def _on_back(self, _btn: Gtk.Button) -> None:
        if self._step_idx > 0:
            self.go_to_step(self._step_idx - 1)

    def _on_next(self, _btn: Gtk.Button) -> None:
        if self._step_idx < len(STEPS) - 1:
            self.go_to_step(self._step_idx + 1)
        else:
            self._finish()

    def update_runtime_status(self, state: DashboardState | None) -> None:
        self._state = state
        self._sync_ui_state()

    def _on_skip_clicked(self, *_args) -> bool:
        self._finish()
        return True

    def _finish(self) -> None:
        if self._flash_test_active and self._on_stop_idle_alert:
            self._on_stop_idle_alert()
        final_cfg = replace(self._config, onboarding_completed=True)
        install_global_shortcut(final_cfg.shortcut_binding)
        self._config = final_cfg
        self.hide()
        self._on_complete(final_cfg)
