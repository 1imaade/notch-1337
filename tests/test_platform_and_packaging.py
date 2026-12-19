"""Tests for i18n, DBus state serialization, updater, desktop entry, and .pyz packaging."""

import json
import subprocess
import sys
import time
import zipfile

from attedno.dbus_service import serialize_dashboard_state
from attedno.i18n import is_rtl, tr
from attedno.math_core import build_dashboard_state
from attedno.models import AppConfig
from attedno.platform.autostart import desktop_entry_content
from attedno.platform.updater import is_newer_version, parse_semver
from attedno.tracker.simulator import CampusSimulator
from scripts.build_pyz import build_pyz


def test_i18n_translations_and_rtl():
    assert tr("en", "on_track") == "On Track"
    assert tr("fr", "on_track") == "En cours"
    assert tr("ar", "on_track") == "قيد التتبع"
    assert is_rtl("ar") is True
    assert is_rtl("en") is False


def test_dbus_state_serialization():
    from gi.repository import Gio
    from attedno.dbus_service import DBUS_BUS_NAME, DBUS_INTERFACE_NAME

    assert Gio.dbus_is_name(DBUS_BUS_NAME)
    assert Gio.dbus_is_interface_name(DBUS_INTERFACE_NAME)

    sim = CampusSimulator(username="iait-lac")
    now = time.time()
    cfg = AppConfig(simulate_mode=True, panel_position="right")
    att, intra = sim.get_portals(now)
    state = build_dashboard_state(
        now_ts=now,
        username="iait-lac",
        sessions=sim.get_sessions(now),
        config=cfg,
        attendo=att,
        intra=intra,
    )
    raw = serialize_dashboard_state(state, cfg)
    data = json.loads(raw)
    assert data["username"] == "iait-lac"
    assert data["panel_position"] == "right"
    assert len(data["days"]) == 7
    assert len(data["sessions"]) >= 1
    assert "daily_pace_hm" in data
    assert "next_hour_in_hm" in data
    assert "host_short" in data["sessions"][0]
    assert data["profile"]["campus"] == "1337 Benguerir"
    assert data["profile"]["cohort"] == "Sep 2024"
    assert data["profile"]["level"] == 7.42


def test_semver_comparison():
    assert parse_semver("v1.2.3") == (1, 2, 3)
    assert is_newer_version("v1.0.1", "1.0.0") is True
    assert is_newer_version("1.0.0", "1.0.0") is False


def test_desktop_entry_format():
    content = desktop_entry_content(autostart=True)
    assert "[Desktop Entry]" in content
    assert "X-GNOME-Autostart-enabled=true" in content


def test_pyz_packaging_and_cli_version(tmp_path):
    pyz_path = build_pyz(tmp_path / "attedno-test.pyz")
    assert pyz_path.exists()
    assert zipfile.is_zipfile(pyz_path)

    with zipfile.ZipFile(pyz_path, "r") as zf:
        assert any(n.startswith("extension/attedno@1337.ma/") for n in zf.namelist())

    res = subprocess.run(
        [sys.executable, str(pyz_path), "--version"],
        capture_output=True,
        text=True,
        timeout=5,
        check=True,
    )
    assert "1337-attedno" in res.stdout


def test_uninstall_widget_removes_installed_artifacts(tmp_path, monkeypatch):
    from attedno.constants import APP_SLUG
    from attedno.platform.autostart import SYSTEMD_UNIT_NAME, uninstall_widget

    data_home = tmp_path / "share"
    cfg_home = tmp_path / "config"
    cache_home = tmp_path / "cache"
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("XDG_DATA_HOME", str(data_home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(cfg_home))
    monkeypatch.setenv("XDG_CACHE_HOME", str(cache_home))
    monkeypatch.setattr("attedno.platform.autostart.remove_global_shortcut", lambda: None)
    monkeypatch.setattr("attedno.platform.autostart.shutil.which", lambda _cmd: None)

    app_desktop = data_home / "applications" / f"{APP_SLUG}.desktop"
    unit_file = cfg_home / "systemd" / "user" / SYSTEMD_UNIT_NAME
    widget_data = data_home / APP_SLUG / "web_cookies.sqlite"
    widget_cfg = cfg_home / APP_SLUG / "config.json"
    widget_cache = cache_home / APP_SLUG / "icons"
    src_clone = data_home / "notch-1337-src" / "README.md"
    for f in (app_desktop, unit_file, widget_data, widget_cfg, widget_cache, src_clone):
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("x", encoding="utf-8")

    removed = uninstall_widget(stop_service=False)
    assert not app_desktop.exists()
    assert not unit_file.exists()
    assert not (data_home / APP_SLUG).exists()
    assert not (cfg_home / APP_SLUG).exists()
    assert not (cache_home / APP_SLUG).exists()
    assert not (data_home / "notch-1337-src").exists()
    assert len(removed) >= 5


def test_idle_alert_hex_and_presets():
    from attedno.platform.idle_alert import SOUND_PRESETS, parse_hex_rgb

    r, g, b = parse_hex_rgb("#FF4000")
    assert round(r, 3) == 1.0
    assert round(g, 2) == 0.25
    assert b == 0.0

    r3, g3, b3 = parse_hex_rgb("#0f8")
    assert r3 == 0.0 and g3 == 1.0 and round(b3, 2) == 0.53

    # Fallback on invalid hex
    assert parse_hex_rgb("invalid") == (251 / 255.0, 216 / 255.0, 118 / 255.0)
    assert {"bell", "soft_chime", "warning"}.issubset(SOUND_PRESETS.keys())


def test_dbus_xml_exposes_idle_alert_signal_and_method():
    from attedno.dbus_service import DBUS_XML
    from attedno.platform.idle_alert import ScreenFlashController

    assert 'name="TestIdleAlert"' in DBUS_XML
    assert 'name="TestIdleSound"' in DBUS_XML
    assert 'name="StopIdleAlert"' in DBUS_XML
    assert 'name="RegisterIdleFlash"' in DBUS_XML
    assert 'name="OpenTutorial"' in DBUS_XML
    assert 'name="IdleAlertTriggered"' in DBUS_XML
    assert 'name="IdleAlertStopped"' in DBUS_XML
    assert 'name="color_hex"' in DBUS_XML
    assert 'name="opacity"' in DBUS_XML
    assert 'name="duration_sec"' in DBUS_XML
    assert ScreenFlashController.DEFAULT_DURATION_SEC == 15.0


def test_shortcut_default_alt_space_and_config(tmp_path):
    from attedno.config import load_config
    from attedno.models import AppConfig
    from attedno.platform.autostart import format_shortcut_label

    assert AppConfig().shortcut_binding == "<Alt>space"
    assert format_shortcut_label("<Alt>space") == "Alt + Space"

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps({"shortcut_binding": "<Bad>key", "onboarding_completed": True}),
        encoding="utf-8",
    )
    loaded = load_config(cfg_path)
    assert loaded.shortcut_binding == "<Alt>space"
    assert loaded.onboarding_completed is True


def test_config_clamps_idle_threshold_and_opacity(tmp_path):
    from attedno.config import load_config

    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        json.dumps(
            {
                "idle_threshold_sec": 3,
                "idle_opacity": 0.99,
                "idle_color_hex": "#10B981",
                "idle_sound_enabled": True,
                "idle_sound_preset": "bell",
            }
        ),
        encoding="utf-8",
    )
    loaded = load_config(cfg_path)
    assert loaded.idle_threshold_sec == 5
    assert loaded.idle_opacity == 0.95
    assert loaded.idle_color_hex == "#10B981"
    assert loaded.idle_sound_enabled is True
    assert loaded.idle_sound_preset == "bell"


def test_config_bar_right_and_offset_roundtrip(tmp_path):
    from attedno.config import load_config, save_config

    cfg_path = tmp_path / "config.json"
    cfg = AppConfig(panel_position="bar_right", bar_offset_x=1480, pill_offset_x=897)
    save_config(cfg, cfg_path)
    loaded = load_config(cfg_path)
    assert loaded.panel_position == "bar_right"
    assert loaded.bar_offset_x == 1480
    assert loaded.pill_offset_x == 897


def test_pyz_embeds_build_commit_and_updater_cooldown(tmp_path, monkeypatch):
    from attedno.platform import updater

    fake_sha = "a" * 40
    out = build_pyz(tmp_path / "test-commit.pyz", commit_sha=fake_sha)
    with zipfile.ZipFile(out, "r") as zf:
        assert "attedno/_build_info.pyc" in zf.namelist()
    proc = subprocess.run(
        [
            sys.executable,
            "-c",
            f"import sys; sys.path.insert(0, {str(out)!r}); from attedno import _build_info; print(_build_info.BUILD_COMMIT)",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    assert proc.stdout.strip() == fake_sha

    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    assert updater.is_installed_pyz_runtime() is False
    assert updater._is_sha_in_cooldown(fake_sha, now_ts=1000.0) is False
    updater._record_failed_sha(fake_sha, now_ts=1000.0)
    assert updater._is_sha_in_cooldown(fake_sha, now_ts=1100.0) is True
    assert updater._is_sha_in_cooldown(fake_sha, now_ts=3000.0) is False
