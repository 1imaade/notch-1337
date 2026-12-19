"""Built-in WebKit2 sign-in window for Attendo & 42 Intra cookie fallback."""

from __future__ import annotations

from typing import Callable

from ..constants import ATTENDO_LOGIN_URL, INTRA_PROFILE_URL
from .cookies import save_local_cookies


def open_webkit_login_window(
    target: str = "attendo",
    on_cookies_saved: Callable[[], None] | None = None,
) -> bool:
    """Open an isolated GTK WebKit2 login window and harvest session cookies on completion."""
    try:
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("WebKit2", "4.1")
        from gi.repository import Gtk, WebKit2
    except Exception:
        try:
            import gi

            gi.require_version("WebKit2", "4.0")
            from gi.repository import Gtk, WebKit2
        except Exception:
            return False

    start_url = INTRA_PROFILE_URL if target == "intra" else ATTENDO_LOGIN_URL

    win = Gtk.Window(title="Sign In — 1337 Attendo & 42 Intra")
    win.set_default_size(960, 680)
    win.set_position(Gtk.WindowPosition.CENTER)

    vbox = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
    header = Gtk.HeaderBar(title="Sign In", subtitle=start_url)
    header.set_show_close_button(True)

    btn_attendo = Gtk.Button(label="Attendo")
    btn_intra = Gtk.Button(label="42 Intra")
    btn_save = Gtk.Button(label="Finish & Sync")
    btn_save.get_style_context().add_class("suggested-action")
    header.pack_start(btn_attendo)
    header.pack_start(btn_intra)
    header.pack_end(btn_save)
    win.set_titlebar(header)

    context = WebKit2.WebContext.get_default()
    cookie_mgr = context.get_cookie_manager()
    webview = WebKit2.WebView.new_with_context(context)
    scrolled = Gtk.ScrolledWindow()
    scrolled.add(webview)
    vbox.pack_start(scrolled, True, True, 0)
    win.add(vbox)

    def harvest_and_notify(close_after: bool = False) -> None:
        collected: dict[str, tuple[str, str]] = {}

        def on_attendo_cookies(mgr, res):
            try:
                cookies = mgr.get_cookies_finish(res)
                for c in cookies:
                    if c.get_name() == "student_token" and c.get_value():
                        collected["student_token"] = ("attendo.1337.ma", c.get_value())
            except Exception:
                pass
            cookie_mgr.get_cookies(INTRA_PROFILE_URL, None, on_intra_cookies)

        def on_intra_cookies(mgr, res):
            try:
                cookies = mgr.get_cookies_finish(res)
                for c in cookies:
                    if c.get_name() == "_intra_42_session_production" and c.get_value():
                        collected["_intra_42_session_production"] = ("intra.42.fr", c.get_value())
            except Exception:
                pass
            if collected:
                save_local_cookies(collected)
                if on_cookies_saved:
                    on_cookies_saved()
            if close_after:
                win.destroy()

        cookie_mgr.get_cookies(ATTENDO_LOGIN_URL, None, on_attendo_cookies)

    def on_uri_changed(view, _param):
        uri = view.get_uri() or ""
        header.set_subtitle(uri)
        if ("attendo.1337.ma" in uri and "/students/login" not in uri) or (
            ("profile.intra.42.fr" in uri or "profile-v3.intra.42.fr" in uri)
            and "signin" not in uri
            and "auth.42.fr" not in uri
        ):
            harvest_and_notify(close_after=False)

    webview.connect("notify::uri", on_uri_changed)
    btn_attendo.connect("clicked", lambda *_: webview.load_uri(ATTENDO_LOGIN_URL))
    btn_intra.connect("clicked", lambda *_: webview.load_uri(INTRA_PROFILE_URL))
    btn_save.connect("clicked", lambda *_: harvest_and_notify(close_after=True))

    webview.load_uri(start_url)
    win.show_all()
    return True
