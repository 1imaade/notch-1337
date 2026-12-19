"""CLI entry point for 1337-attedno-widget."""

from __future__ import annotations

import argparse
import os
import sys

# On GNOME Wayland, force XWayland GDK backend when DISPLAY is set so GTK windows
# honor exact top-center coordinates instead of being forced to screen center.
if os.environ.get("DISPLAY") and "GDK_BACKEND" not in os.environ:
    os.environ["GDK_BACKEND"] = "x11"

from . import __version__
from .platform.autostart import install_desktop_entries, install_gnome_extension, uninstall_widget


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="1337-attedno",
        description="1337 Attendo & 42 Logtime native GNOME Top-Bar indicator (next to time & battery)",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "--simulate",
        action="store_true",
        help="Run with realistic simulated campus sessions & Attendo/Intra data",
    )
    parser.add_argument(
        "--headless",
        action="store_true",
        help="Run only the DBus daemon without the AppIndicator3 tray icon",
    )
    parser.add_argument(
        "--install",
        action="store_true",
        help="Install GNOME Shell Top-Bar extension, desktop entry, and autostart",
    )
    parser.add_argument(
        "--uninstall",
        action="store_true",
        help="Uninstall notch | 1337 service, shortcut, extension, and local data",
    )
    parser.add_argument(
        "--no-autostart",
        action="store_true",
        help="Used with --install to skip GNOME login autostart",
    )
    parser.add_argument(
        "--toggle",
        action="store_true",
        help="Toggle the Notch dashboard on the running attedno service",
    )
    parser.add_argument(
        "--tutorial",
        action="store_true",
        help="Open the first-use setup tutorial on the running attedno service",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.toggle or args.tutorial:
        from gi.repository import Gio

        method = "OpenTutorial" if args.tutorial else "ToggleNotch"
        bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        bus.call_sync(
            "org.attedno.Service",
            "/org/attedno/Service",
            "org.attedno.Service",
            method,
            None,
            None,
            Gio.DBusCallFlags.NONE,
            1000,
            None,
        )
        return 0
    if args.install:
        ext_dir = install_gnome_extension(enable=True)
        app_file, auto_file = install_desktop_entries(enable_autostart=not args.no_autostart)
        if ext_dir:
            print(f"Installed & enabled GNOME Top-Bar extension: {ext_dir}")
        print(f"Installed desktop entry: {app_file}")
        if auto_file:
            print(f"Installed autostart entry: {auto_file}")
        return 0
    if args.uninstall:
        removed = uninstall_widget(stop_service=True)
        print(f"Uninstalled notch | 1337 ({len(removed)} item(s) removed).")
        return 0

    from .ui.app import AttednoApp

    app = AttednoApp(force_simulate=args.simulate, headless=args.headless)
    return app.run()


if __name__ == "__main__":
    sys.exit(main())
