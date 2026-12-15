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
