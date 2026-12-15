"""Global idle time measurement via X11 ScreenSaver (libXss) with Mutter DBus fallback."""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import time


def _is_x11_session() -> bool:
    return os.environ.get("XDG_SESSION_TYPE", "").strip().lower() != "wayland" and bool(
        os.environ.get("DISPLAY")
    )


class _XScreenSaverInfo(ctypes.Structure):
    _fields_ = [
        ("window", ctypes.c_ulong),
        ("state", ctypes.c_int),
        ("kind", ctypes.c_int),
        ("til_or_since", ctypes.c_ulong),
        ("idle", ctypes.c_ulong),
        ("eventMask", ctypes.c_ulong),
    ]


class IdleMonitor:
    """Measures workstation user inactivity in seconds across X11 and GNOME Wayland."""

    def __init__(self) -> None:
        self._last_local_input = time.monotonic()
        self._x11 = None
        self._xss = None
        self._display = None
        self._root = 0
        self._dbus_proxy = None
        self._init_backends()

    def _init_backends(self) -> None:
        if _is_x11_session():
            try:
                x11_lib = ctypes.util.find_library("X11") or "libX11.so.6"
                xss_lib = ctypes.util.find_library("Xss") or "libXss.so.1"
                self._x11 = ctypes.CDLL(x11_lib)
                self._xss = ctypes.CDLL(xss_lib)
                self._x11.XOpenDisplay.restype = ctypes.c_void_p
                self._x11.XOpenDisplay.argtypes = [ctypes.c_char_p]
                self._x11.XDefaultScreen.argtypes = [ctypes.c_void_p]
                self._x11.XRootWindow.restype = ctypes.c_ulong
                self._x11.XRootWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
                self._x11.XFree.argtypes = [ctypes.c_void_p]
                self._xss.XScreenSaverAllocInfo.restype = ctypes.POINTER(_XScreenSaverInfo)
                self._xss.XScreenSaverQueryInfo.argtypes = [
                    ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(_XScreenSaverInfo)
                ]
                disp = self._x11.XOpenDisplay(None)
                if disp:
                    self._display = disp
                    self._root = self._x11.XRootWindow(disp, self._x11.XDefaultScreen(disp))
            except OSError:
                self._display = None

        try:
            from gi.repository import Gio

            self._dbus_proxy = Gio.DBusProxy.new_for_bus_sync(
                Gio.BusType.SESSION,
                Gio.DBusProxyFlags.DO_NOT_LOAD_PROPERTIES,
                None,
                "org.gnome.Mutter.IdleMonitor",
                "/org/gnome/Mutter/IdleMonitor/Core",
                "org.gnome.Mutter.IdleMonitor",
                None,
            )
        except Exception:
            self._dbus_proxy = None

    def notify_local_activity(self) -> None:
        self._last_local_input = time.monotonic()

    def _query_system_idle(self) -> float | None:
        if self._display and self._xss:
            try:
                info = self._xss.XScreenSaverAllocInfo()
                if info:
                    ok = self._xss.XScreenSaverQueryInfo(self._display, self._root, info)
                    idle_ms = info.contents.idle
                    self._x11.XFree(info)
                    if ok:
                        return idle_ms / 1000.0
            except Exception:
                pass

        if self._dbus_proxy:
            try:
                res = self._dbus_proxy.call_sync("GetIdletime", None, 0, 500, None)
                if res is not None:
                    idle_ms = res.unpack()[0]
                    return float(idle_ms) / 1000.0
            except Exception:
                pass
        return None

    def get_idle_seconds(self) -> float:
        """Return min(system_idle, local_input_idle) in seconds."""
        local_idle = max(0.0, time.monotonic() - self._last_local_input)
        sys_idle = self._query_system_idle()
        if sys_idle is None:
            return local_idle
        return min(sys_idle, local_idle) if local_idle < 2.0 else sys_idle

    def close(self) -> None:
        if self._display and self._x11:
            try:
                self._x11.XCloseDisplay(self._display)
            except Exception:
                pass
            self._display = None
