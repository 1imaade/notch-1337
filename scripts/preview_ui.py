#!/usr/bin/env python3
"""Render Hover and Click (Today / Stats / Sessions) Notch previews to PNG."""

from __future__ import annotations

import sys
import time
from pathlib import Path

import cairo
import gi

gi.require_version("Gtk", "3.0")
from gi.repository import GLib, Gtk

from attedno.math_core import build_dashboard_state
from attedno.models import AppConfig
from attedno.tracker.simulator import CampusSimulator
from attedno.ui.notch_window import NotchWindow
from attedno.ui.onboarding import OnboardingWindow
from attedno.ui.preferences import PreferencesWindow


def render_snapshot(widget: Gtk.Widget, out_path: Path) -> None:
    alloc = widget.get_allocation()
    w, h = max(1, alloc.width), max(1, alloc.height)
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    cr = cairo.Context(surface)
    cr.set_source_rgba(74 / 255, 68 / 255, 134 / 255, 1.0)
    cr.paint()
    widget.draw(cr)
    surface.write_to_png(str(out_path))


def main() -> int:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("dist/preview")
    out_dir.mkdir(parents=True, exist_ok=True)

    sim = CampusSimulator(username="iait-lac")
    now = time.time()
    cfg = AppConfig(simulate_mode=True)
    att, intra = sim.get_portals(now)
    state = build_dashboard_state(
        now_ts=now,
        username="iait-lac",
        sessions=sim.get_sessions(now),
        config=cfg,
        attendo=att,
        intra=intra,
    )

    notch = NotchWindow(
        on_refresh=lambda: None,
        on_open_prefs=lambda: None,
        on_open_login=lambda _t: None,
        on_toggle_off_today=lambda: None,
    )
    notch.update_state(state, cfg)
    notch.show_mode("expanded", instant=True)

    prefs = PreferencesWindow(
        config=cfg,
        state=state,
        ext_active=True,
        on_config_changed=lambda _c: None,
        on_sync_now=lambda: None,
        on_open_login=lambda _t: None,
        on_quit=lambda: None,
    )
    prefs.show_all()

    onb = OnboardingWindow(
        config=cfg,
        state=state,
        on_config_changed=lambda _c: None,
        on_open_login=lambda _t: None,
        on_complete=lambda _c: None,
    )
    onb.show_all()

    def start_notch() -> bool:
        notch.show_intro_preview(0.75)
        GLib.timeout_add(120, snap_intro)
        return False

    def snap_intro() -> bool:
        render_snapshot(notch, out_dir / "notch_intro.png")
        notch._finish_intro(skip_to_expanded=True)
        notch.show_mode("expanded", instant=True)
        GLib.timeout_add(160, snap_now)
        return False

    def snap_now() -> bool:
        render_snapshot(notch, out_dir / "notch_click_now.png")
        notch._switch_tab("week", instant=True)
        GLib.timeout_add(90, snap_week)
        return False

    def snap_week() -> bool:
        render_snapshot(notch, out_dir / "notch_click_week.png")
        notch._switch_tab("stats", instant=True)
        GLib.timeout_add(90, snap_stats)
        return False

    def snap_stats() -> bool:
        render_snapshot(notch, out_dir / "notch_click_stats.png")
        notch._switch_tab("sessions", instant=True)
        GLib.timeout_add(90, snap_sessions)
        return False

    def snap_sessions() -> bool:
        render_snapshot(notch, out_dir / "notch_click_sessions.png")
        notch._switch_tab("profile", instant=True)
        GLib.timeout_add(90, snap_profile)
        return False

    def snap_profile() -> bool:
        render_snapshot(notch, out_dir / "notch_click_profile.png")
        render_snapshot(prefs, out_dir / "prefs_topbar.png")
        prefs._switch_tab("targets", instant=True)
        GLib.timeout_add(90, snap_prefs_targets)
        return False

    def snap_prefs_targets() -> bool:
        render_snapshot(prefs, out_dir / "prefs_targets.png")
        prefs._switch_tab("accounts", instant=True)
        GLib.timeout_add(90, snap_prefs_accounts)
        return False

    def snap_prefs_accounts() -> bool:
        render_snapshot(prefs, out_dir / "prefs_accounts.png")
        prefs._switch_tab("about", instant=True)
        GLib.timeout_add(220, snap_prefs_about)
        return False

    def snap_prefs_about() -> bool:
        render_snapshot(prefs, out_dir / "prefs_about.png")
        onb.go_to_step(0, instant=True)
        GLib.timeout_add(90, snap_onb_1)
        return False

    def snap_onb_1() -> bool:
        render_snapshot(onb, out_dir / "onboarding_1.png")
        onb.go_to_step(1, instant=True)
        GLib.timeout_add(90, snap_onb_2)
        return False

    def snap_onb_2() -> bool:
        render_snapshot(onb, out_dir / "onboarding_2.png")
        onb.go_to_step(2, instant=True)
        GLib.timeout_add(90, snap_onb_3)
        return False

    def snap_onb_3() -> bool:
        render_snapshot(onb, out_dir / "onboarding_3.png")
        onb.go_to_step(3, instant=True)
        GLib.timeout_add(90, snap_onb_4)
        return False

    def snap_onb_4() -> bool:
        render_snapshot(onb, out_dir / "onboarding_4.png")
        onb.go_to_step(4, instant=True)
        GLib.timeout_add(90, snap_onb_5)
        return False

    def snap_onb_5() -> bool:
        render_snapshot(onb, out_dir / "onboarding_5.png")
        Gtk.main_quit()
        return False

    GLib.timeout_add(200, start_notch)
    Gtk.main()
    print(f"Saved Notch previews to {out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
