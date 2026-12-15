"""Lock screen inactivity alert: one-time desktop notification sound and GTK fullscreen color flash."""

from __future__ import annotations

import shutil
import subprocess
import time
from pathlib import Path

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

SOUND_PRESETS: dict[str, tuple[str, str, str]] = {
    "bell": ("/usr/share/sounds/freedesktop/stereo/bell.oga", "bell", "Notification Bell"),
    "soft_chime": ("/usr/share/sounds/freedesktop/stereo/complete.oga", "complete", "Soft Chime"),
    "warning": ("/usr/share/sounds/freedesktop/stereo/dialog-warning.oga", "dialog-warning", "Warning Tone"),
}


def parse_hex_rgb(color_hex: str) -> tuple[float, float, float]:
    """Parse '#RRGGBB' or '#RGB' into normalized (r, g, b) floats."""
    raw = (color_hex or "").strip().lstrip("#")
    if len(raw) == 3:
        raw = "".join(ch * 2 for ch in raw)
    if len(raw) == 6:
        try:
            r = int(raw[0:2], 16) / 255.0
            g = int(raw[2:4], 16) / 255.0
            b = int(raw[4:6], 16) / 255.0
            return (r, g, b)
        except ValueError:
            pass
    return (251 / 255.0, 216 / 255.0, 118 / 255.0)


def play_notification_sound(preset: str = "bell") -> bool:
    """Play a single non-blocking desktop notification sound using available system audio tools."""
    oga_path, icon_id, _label = SOUND_PRESETS.get(preset, SOUND_PRESETS["bell"])
    cmd: list[str] | None = None
    if Path(oga_path).is_file():
        for player in ("pw-play", "paplay"):
            exe = shutil.which(player)
            if exe:
                cmd = [exe, oga_path]
                break
    if cmd is None:
        canberra = shutil.which("canberra-gtk-play")
        if canberra:
            cmd = [canberra, "-i", icon_id, "-d", "notch-1337-lock-reminder"]
    if cmd is None:
        return False
    try:
        subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        return True
    except OSError:
        return False


class ScreenFlashController:
    """GTK click-through full-screen solid color flash fallback when GNOME extension lacks flash."""

    DEFAULT_DURATION_SEC = 15.0

    def __init__(self) -> None:
        self._windows: list[Gtk.Window] = []
        self._timer: int = 0
        self._rgb: tuple[float, float, float] = (0.98, 0.85, 0.46)
        self._peak_alpha: float = 0.82
        self._cur_alpha: float = 0.0
        self._duration_sec: float = self.DEFAULT_DURATION_SEC
        self._start_ts: float = 0.0

    def is_active(self) -> bool:
        return self._timer != 0

    def stop(self) -> None:
        if self._timer:
            GLib.source_remove(self._timer)
            self._timer = 0
        self._cur_alpha = 0.0
        for win in self._windows:
            try:
                win.destroy()
            except Exception:
                pass
        self._windows.clear()

    def flash(
        self,
        color_hex: str = "#FBD876",
        opacity: float = 0.82,
        duration_sec: float = DEFAULT_DURATION_SEC,
    ) -> None:
        self.stop()
        display = Gdk.Display.get_default()
        if display is None:
            return
        self._rgb = parse_hex_rgb(color_hex)
        self._peak_alpha = max(0.65, min(0.95, float(opacity)))
        self._duration_sec = max(1.0, min(60.0, float(duration_sec)))
        self._cur_alpha = 0.0
        self._start_ts = time.monotonic()

        n_mon = max(1, display.get_n_monitors())
        for idx in range(n_mon):
            mon = display.get_monitor(idx)
            geom = mon.get_geometry() if mon else None
            win = Gtk.Window(type=Gtk.WindowType.TOPLEVEL)
            win.set_decorated(False)
            win.set_resizable(False)
            win.set_skip_taskbar_hint(True)
            win.set_skip_pager_hint(True)
            win.set_keep_above(True)
            win.set_accept_focus(False)
            win.set_focus_on_map(False)
            win.set_type_hint(Gdk.WindowTypeHint.NOTIFICATION)
            win.set_app_paintable(True)
            screen = win.get_screen()
            if screen and screen.get_rgba_visual():
                win.set_visual(screen.get_rgba_visual())
            if geom:
                win.set_default_size(geom.width, geom.height)
                win.move(geom.x, geom.y)
            win.connect("draw", self._on_draw)
            win.show_all()
            try:
                if screen and hasattr(win, "fullscreen_on_monitor"):
                    win.fullscreen_on_monitor(screen, idx)
                else:
                    win.fullscreen()
            except Exception:
                pass
            if win.get_window():
                win.get_window().input_shape_combine_region(cairo.Region(), 0, 0)
            self._windows.append(win)

        if self._windows:
            self._timer = GLib.timeout_add(16, self._tick)

    def _on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        cr.save()
        cr.set_operator(cairo.OPERATOR_SOURCE)
        cr.set_source_rgba(*self._rgb, self._cur_alpha)
        cr.paint()
        cr.restore()
        return False

    def _tick(self) -> bool:
        elapsed = time.monotonic() - self._start_ts
        if elapsed >= self._duration_sec:
            self._cur_alpha = 0.0
            self.stop()
            return False

        # 1.0s rhythmic flash cycle: 160ms ease-out rise -> 240ms hold -> 420ms fade -> 180ms pause
        cycle = elapsed % 1.0
        if cycle < 0.16:
            p = cycle / 0.16
            e = 1.0 - (1.0 - p) ** 3
            self._cur_alpha = self._peak_alpha * e
        elif cycle < 0.40:
            self._cur_alpha = self._peak_alpha
        elif cycle < 0.82:
            p = (cycle - 0.40) / 0.42
            e = 1.0 - (1.0 - p) ** 3
            self._cur_alpha = self._peak_alpha * (1.0 - e)
        else:
            self._cur_alpha = 0.0

        for win in self._windows:
            win.queue_draw()
        return True
