"""XDG Desktop Entry, systemd user service, GNOME Extension installer, and zipapp assets."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

from ..constants import APP_DISPLAY_NAME, APP_SLUG, xdg_cache_dir, xdg_config_dir, xdg_data_dir

EXTENSION_UUID = "attedno@1337.ma"
SYSTEMD_UNIT_NAME = "attedno.service"


def installed_pyz_path() -> Path:
    return xdg_data_dir() / "1337-attedno.pyz"


def _repo_root() -> Path | None:
    candidate = Path(__file__).resolve().parent.parent.parent
    if (candidate / "attedno" / "__main__.py").is_file():
        return candidate
    return None


def install_runtime_bundle() -> Path:
    """Install an executable standalone bundle under ~/.local/share/1337-attedno-widget/1337-attedno.pyz and ~/.local/bin/attedno."""
    dest_pyz = installed_pyz_path()
    dest_pyz.parent.mkdir(parents=True, exist_ok=True)

    current = Path(sys.argv[0]).resolve() if sys.argv else None
    if current and current.is_file() and current.name.endswith(".pyz") and zipfile.is_zipfile(current):
        if current != dest_pyz:
            shutil.copy2(current, dest_pyz)
    else:
        root = _repo_root()
        if root is not None:
            dist_pyz = root / "dist" / "1337-attedno.pyz"
            build_script = root / "scripts" / "build_pyz.py"
            if not dist_pyz.exists() and build_script.is_file():
                subprocess.run([sys.executable, str(build_script)], check=False, capture_output=True)
            if dist_pyz.is_file():
                shutil.copy2(dist_pyz, dest_pyz)

    if dest_pyz.exists():
        os.chmod(dest_pyz, 0o755)
        bin_dir = Path.home() / ".local" / "bin"
        bin_dir.mkdir(parents=True, exist_ok=True)
        cli_link = bin_dir / "attedno"
        cli_link.write_text(f'#!/usr/bin/env bash\nexec python3 "{dest_pyz}" "$@"\n', encoding="utf-8")
        os.chmod(cli_link, 0o755)
        return dest_pyz

    return Path(sys.executable)


def resolve_exec_command() -> str:
    """Resolve an absolute working Exec command independent of working directory."""
    pyz = installed_pyz_path()
    if pyz.is_file():
        return f"{sys.executable} {pyz}"
    if sys.argv and sys.argv[0].endswith(".pyz"):
        return f"{sys.executable} {Path(sys.argv[0]).resolve()}"
    root = _repo_root()
    if root is not None:
        return f"env PYTHONPATH={root} {sys.executable} -m attedno"
    if shutil.which("attedno"):
        return "attedno"
    return f"{sys.executable} -m attedno"


def extract_zipapp_assets() -> Path | None:
    """When running inside a .pyz archive, extract assets/ and extension/ into ~/.local/share/1337-attedno-widget/."""
    archive = Path(sys.argv[0]).resolve() if sys.argv else None
    if not archive or not archive.is_file() or not zipfile.is_zipfile(archive):
        return None
    dest = xdg_data_dir()
    dest.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive, "r") as zf:
        for member in zf.namelist():
            if not (member.startswith("assets/") or member.startswith("extension/")) or member.endswith("/"):
                continue
            out_path = dest / member
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_bytes(zf.read(member))
    return dest


def _locate_extension_source() -> Path | None:
    repo_ext = Path(__file__).resolve().parent.parent.parent / "extension" / EXTENSION_UUID
    if repo_ext.is_dir():
        return repo_ext
    extract_zipapp_assets()
    data_ext = xdg_data_dir() / "extension" / EXTENSION_UUID
    if data_ext.is_dir():
        return data_ext
    return None


def locate_asset(filename: str) -> str:
    """Resolve a bundled asset file path from repo checkout or extracted zipapp assets."""
    repo_asset = Path(__file__).resolve().parent.parent.parent / "assets" / filename
    if repo_asset.is_file():
        return str(repo_asset)
    extract_zipapp_assets()
    data_asset = xdg_data_dir() / "assets" / filename
    if data_asset.is_file():
        return str(data_asset)
    return ""


def _gnome_shell_major_version() -> int | None:
    """Return the installed GNOME Shell major version (e.g. 42, 46), or None."""
    if not shutil.which("gnome-shell"):
        return None
    try:
        res = subprocess.run(
            ["gnome-shell", "--version"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        m = re.search(r"(\d+)(?:\.\d+)?", res.stdout or "")
        return int(m.group(1)) if m else None
    except (OSError, subprocess.SubprocessError, ValueError):
        return None


def _adapt_extension_for_legacy_gnome(ext_root: Path, major: int) -> None:
    """Convert ESM extension.js and metadata.json to GNOME 42-44 legacy GJS format."""
    meta_path = ext_root / "metadata.json"
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            versions = list(meta.get("shell-version") or [])
            for v in ("42", "43", "44", str(major)):
                if v not in versions:
                    versions.insert(0, v)
            meta["shell-version"] = versions
            meta_path.write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        except (OSError, ValueError):
            pass

    ext_js = ext_root / "extension.js"
    if ext_js.is_file():
        src = ext_js.read_text(encoding="utf-8")
        esm_header = (
            "import Clutter from 'gi://Clutter';\n"
            "import Gio from 'gi://Gio';\n"
            "import GLib from 'gi://GLib';\n"
            "import GObject from 'gi://GObject';\n"
            "import St from 'gi://St';\n"
            "import Cairo from 'gi://cairo';\n\n"
            "import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';\n"
            "import * as Main from 'resource:///org/gnome/shell/ui/main.js';\n"
            "import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';\n"
        )
        legacy_header = (
            "const { Clutter, Gio, GLib, GObject, St } = imports.gi;\n"
            "const Cairo = imports.cairo;\n"
            "const Main = imports.ui.main;\n"
            "const PanelMenu = imports.ui.panelMenu;\n"
        )
        if esm_header in src:
            src = src.replace(esm_header, legacy_header, 1)
        src = src.replace("export default class AttendoExtension extends Extension {", "class AttendoExtension {", 1)
        if "function init()" not in src:
            src = src.rstrip() + "\n\nfunction init() {\n    return new AttendoExtension();\n}\n"
        ext_js.write_text(src, encoding="utf-8")


def install_gnome_extension(enable: bool = True) -> Path | None:
    """Install the native GNOME Shell top-bar extension into ~/.local/share/gnome-shell/extensions/."""
    src = _locate_extension_source()
    if src is None:
        return None
    ext_root = (
        Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local/share"))
        / "gnome-shell"
        / "extensions"
        / EXTENSION_UUID
    )
    if ext_root.exists():
        shutil.rmtree(ext_root)
    ext_root.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(src, ext_root)

    major = _gnome_shell_major_version()
    if major is not None and major < 45:
        _adapt_extension_for_legacy_gnome(ext_root, major)

    if enable:
        enabled_ok = False
        if shutil.which("gnome-extensions"):
            res = subprocess.run(
                ["gnome-extensions", "enable", EXTENSION_UUID],
                check=False,
                capture_output=True,
            )
            enabled_ok = res.returncode == 0
        if not enabled_ok:
            try:
                from gi.repository import Gio

                settings = Gio.Settings.new("org.gnome.shell")
                current = list(settings.get_strv("enabled-extensions"))
                if EXTENSION_UUID not in current:
                    current.append(EXTENSION_UUID)
                    settings.set_strv("enabled-extensions", current)
                Gio.Settings.sync()
            except Exception:
                pass
    return ext_root


def is_gnome_extension_enabled() -> bool:
    """Return True if gnome-extensions reports attedno@1337.ma as enabled."""
    if not shutil.which("gnome-extensions"):
        return False
    try:
        res = subprocess.run(
            ["gnome-extensions", "list", "--enabled"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        return EXTENSION_UUID in res.stdout.splitlines()
    except (OSError, subprocess.SubprocessError):
        return False


def desktop_entry_content(autostart: bool = False) -> str:
    exec_cmd = resolve_exec_command()
    lines = [
        "[Desktop Entry]",
        "Type=Application",
        "Version=1.0",
        f"Name={APP_DISPLAY_NAME}",
        "Comment=notch | 1337 — Attendo & 42 Logtime top-bar indicator",
        f"Exec={exec_cmd}",
        "Terminal=false",
        "Categories=Utility;Development;",
        "StartupNotify=false",
    ]
    if autostart:
        lines.append("X-GNOME-Autostart-enabled=true")
    return "\n".join(lines) + "\n"


def install_systemd_service(enable: bool = True) -> Path | None:
    """Install & start systemd --user service so attedno runs automatically without a terminal."""
    if not shutil.which("systemctl"):
        return None
    unit_dir = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")) / "systemd" / "user"
    unit_dir.mkdir(parents=True, exist_ok=True)
    unit_path = unit_dir / SYSTEMD_UNIT_NAME
    exec_cmd = resolve_exec_command()

    unit_text = f"""[Unit]
Description=notch | 1337 — Attendo & 42 Logtime Top-Bar Service
After=graphical-session.target dbus.service
PartOf=graphical-session.target

[Service]
Type=simple
ExecStart={exec_cmd}
Restart=on-failure
RestartSec=3
Environment=GDK_BACKEND=x11

[Install]
WantedBy=graphical-session.target
"""
    unit_path.write_text(unit_text, encoding="utf-8")
    subprocess.run(["systemctl", "--user", "daemon-reload"], check=False, capture_output=True)
    if enable:
        subprocess.run(
            ["systemctl", "--user", "enable", "--now", SYSTEMD_UNIT_NAME],
            check=False,
            capture_output=True,
        )
        subprocess.run(
            ["systemctl", "--user", "restart", SYSTEMD_UNIT_NAME],
            check=False,
            capture_output=True,
        )
    else:
        subprocess.run(
            ["systemctl", "--user", "disable", "--now", SYSTEMD_UNIT_NAME],
            check=False,
            capture_output=True,
        )
    return unit_path


SHORTCUT_LABELS: dict[str, str] = {
    "<Alt>space": "Alt + Space",
    "<Shift>space": "Shift + Space",
    "<Super>space": "Super + Space",
}


def format_shortcut_label(binding: str) -> str:
    return SHORTCUT_LABELS.get(binding, "Alt + Space")


def install_global_shortcut(binding: str = "<Alt>space") -> None:
    """Register Alt+Space (or configured binding) GNOME custom shortcut to toggle the Notch."""
    try:
        from gi.repository import Gio

        base_schema = "org.gnome.settings-daemon.plugins.media-keys"
        item_schema = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
        item_path = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/attedno-toggle/"

        media = Gio.Settings.new(base_schema)
        paths = list(media.get_strv("custom-keybindings"))
        if item_path not in paths:
            paths.append(item_path)
            media.set_strv("custom-keybindings", paths)

        if binding == "<Alt>space":
            wm = Gio.Settings.new("org.gnome.desktop.wm.keybindings")
            wm_keys = list(wm.get_strv("activate-window-menu"))
            if "<Alt>space" in wm_keys:
                wm.set_strv("activate-window-menu", [k for k in wm_keys if k != "<Alt>space"])
                Gio.Settings.sync()
        elif binding == "<Super>space":
            wm = Gio.Settings.new("org.gnome.desktop.wm.keybindings")
            wm_keys = list(wm.get_strv("switch-input-source"))
            if "<Super>space" in wm_keys:
                wm.set_strv("switch-input-source", [k for k in wm_keys if k != "<Super>space"])
                Gio.Settings.sync()

        kb = Gio.Settings.new_with_path(item_schema, item_path)
        kb.set_string("name", "Toggle notch | 1337")
        kb.set_string(
            "command",
            "gdbus call --session --dest org.attedno.Service --object-path /org/attedno/Service --method org.attedno.Service.ToggleNotch",
        )
        if kb.get_string("binding") == binding:
            kb.set_string("binding", "")
            Gio.Settings.sync()
        kb.set_string("binding", binding)
        Gio.Settings.sync()
    except Exception:
        pass


def install_desktop_entries(enable_autostart: bool = True) -> tuple[Path, Path | None]:
    """Install runtime bundle, .desktop entries, global shortcut, and systemd --user autostart."""
    install_runtime_bundle()
    try:
        from ..config import load_config

        binding = load_config().shortcut_binding
    except Exception:
        binding = "<Alt>space"
    install_global_shortcut(binding)
    apps_dir = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local/share")) / "applications"
    apps_dir.mkdir(parents=True, exist_ok=True)
    app_file = apps_dir / f"{APP_SLUG}.desktop"
    app_file.write_text(desktop_entry_content(autostart=False), encoding="utf-8")

    if shutil.which("desktop-file-validate"):
        subprocess.run(["desktop-file-validate", str(app_file)], check=False, capture_output=True)

    auto_dir = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config")) / "autostart"
    auto_file = auto_dir / f"{APP_SLUG}.desktop"
    if enable_autostart:
        unit_path = install_systemd_service(enable=True)
        if unit_path is not None:
            # systemd --user owns lifecycle; remove duplicate XDG autostart to avoid login race.
            if auto_file.exists():
                auto_file.unlink()
            return app_file, unit_path
        auto_dir.mkdir(parents=True, exist_ok=True)
        auto_file.write_text(desktop_entry_content(autostart=True), encoding="utf-8")
        return app_file, auto_file

    if auto_file.exists():
        auto_file.unlink()
    install_systemd_service(enable=False)
    return app_file, None


def sync_autostart_setting(enabled: bool) -> None:
    """Enable or disable the GNOME autostart desktop entry and systemd user service."""
    install_desktop_entries(enable_autostart=enabled)


def remove_global_shortcut() -> None:
    """Unregister the attedno-toggle GNOME custom shortcut if present."""
    try:
        from gi.repository import Gio

        base_schema = "org.gnome.settings-daemon.plugins.media-keys"
        item_schema = "org.gnome.settings-daemon.plugins.media-keys.custom-keybinding"
        item_path = "/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/attedno-toggle/"

        media = Gio.Settings.new(base_schema)
        paths = list(media.get_strv("custom-keybindings"))
        if item_path in paths:
            media.set_strv("custom-keybindings", [p for p in paths if p != item_path])

        kb = Gio.Settings.new_with_path(item_schema, item_path)
        for key in ("name", "command", "binding"):
            kb.reset(key)
        Gio.Settings.sync()
    except Exception:
        pass


def uninstall_widget(*, stop_service: bool = False) -> list[Path]:
    """Remove installed binaries, entries, extension, shortcut, systemd unit, and local data."""
    removed: list[Path] = []
    remove_global_shortcut()

    if shutil.which("gnome-extensions"):
        subprocess.run(
            ["gnome-extensions", "disable", EXTENSION_UUID],
            check=False,
            capture_output=True,
        )

    data_home = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local/share"))
    cfg_home = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))

    file_targets = [
        Path.home() / ".local" / "bin" / "attedno",
        data_home / "applications" / f"{APP_SLUG}.desktop",
        cfg_home / "autostart" / f"{APP_SLUG}.desktop",
    ]
    for path in file_targets:
        if path.exists() or path.is_symlink():
            try:
                path.unlink()
                removed.append(path)
            except OSError:
                pass

    dir_targets = [
        data_home / "gnome-shell" / "extensions" / EXTENSION_UUID,
        data_home / "notch-1337-src",
        xdg_config_dir(),
        xdg_data_dir(),
        xdg_cache_dir(),
    ]
    for dpath in dir_targets:
        if dpath.exists():
            shutil.rmtree(dpath, ignore_errors=True)
            removed.append(dpath)

    unit_path = cfg_home / "systemd" / "user" / SYSTEMD_UNIT_NAME
    if shutil.which("systemctl"):
        subprocess.run(
            ["systemctl", "--user", "disable", SYSTEMD_UNIT_NAME],
            check=False,
            capture_output=True,
        )
    if unit_path.exists():
        try:
            unit_path.unlink()
            removed.append(unit_path)
        except OSError:
            pass
    if shutil.which("systemctl"):
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=False, capture_output=True)
        if stop_service:
            subprocess.run(
                ["systemctl", "--user", "stop", SYSTEMD_UNIT_NAME],
                check=False,
                capture_output=True,
            )
    return removed
