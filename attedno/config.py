"""Atomic JSON configuration storage with safe defaults."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict
from pathlib import Path

from .constants import xdg_config_dir
from .models import AppConfig


def default_config_path() -> Path:
    return xdg_config_dir() / "config.json"


def load_config(path: Path | None = None) -> AppConfig:
    """Load AppConfig from JSON, returning defaults for missing or malformed fields."""
    target = path or default_config_path()
    if not target.exists():
        return AppConfig()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return AppConfig()
    except (OSError, ValueError):
        return AppConfig()

    defaults = AppConfig()
    lang = raw.get("language", defaults.language)
    if lang not in ("en", "fr", "ar"):
        lang = defaults.language

    panel_pos = raw.get("panel_position", defaults.panel_position)
    if panel_pos not in ("bar_right", "right", "center"):
        panel_pos = defaults.panel_position

    target_mode = raw.get("target_mode", defaults.target_mode)
    if target_mode not in ("auto", "manual"):
        target_mode = defaults.target_mode

    browser = raw.get("browser_preference", defaults.browser_preference)
    if browser not in ("auto", "firefox", "zen", "chrome", "brave", "chromium", "webkit"):
        browser = defaults.browser_preference

    idle_pos = raw.get("idle_position", defaults.idle_position)
    if idle_pos not in ("edges", "top", "bottom", "full"):
        idle_pos = defaults.idle_position

    shortcut = raw.get("shortcut_binding", defaults.shortcut_binding)
    if shortcut not in ("<Alt>space", "<Shift>space", "<Super>space"):
        shortcut = defaults.shortcut_binding

    data_source = raw.get("data_source", defaults.data_source)
    if data_source not in ("attendo", "fused"):
        data_source = defaults.data_source

    off_days_raw = raw.get("off_weekdays", defaults.off_weekdays)
    off_weekdays = tuple(
        sorted({int(d) for d in off_days_raw if isinstance(d, (int, float)) and 0 <= int(d) <= 6})
    ) if isinstance(off_days_raw, (list, tuple)) else defaults.off_weekdays
    if len(off_weekdays) >= 7:
        off_weekdays = off_weekdays[:6]

    skipped_raw = raw.get("skipped_dates", defaults.skipped_dates)
    skipped_dates = tuple(
        sorted({str(s) for s in skipped_raw if isinstance(s, str) and len(s) == 10})
    ) if isinstance(skipped_raw, (list, tuple)) else defaults.skipped_dates

    offset_x = raw.get("pill_offset_x", defaults.pill_offset_x)
    if offset_x is not None:
        try:
            offset_x = int(offset_x)
        except (TypeError, ValueError):
            offset_x = None

    bar_offset_x = raw.get("bar_offset_x", defaults.bar_offset_x)
    if bar_offset_x is not None:
        try:
            bar_offset_x = int(bar_offset_x)
        except (TypeError, ValueError):
            bar_offset_x = None

    return AppConfig(
        language=lang,
        panel_position=panel_pos,
        show_eta_in_bar=bool(raw.get("show_eta_in_bar", defaults.show_eta_in_bar)),
        top_bar_mode=bool(raw.get("top_bar_mode", defaults.top_bar_mode)),
        pill_offset_x=offset_x,
        bar_offset_x=bar_offset_x,
        pill_pinned=bool(raw.get("pill_pinned", defaults.pill_pinned)),
        autostart=bool(raw.get("autostart", defaults.autostart)),
        target_mode=target_mode,
        period_target_hours=max(1.0, float(raw.get("period_target_hours", defaults.period_target_hours))),
        manual_daily_minutes=max(15, min(1440, int(raw.get("manual_daily_minutes", defaults.manual_daily_minutes)))),
        period_start_weekday=max(0, min(6, int(raw.get("period_start_weekday", defaults.period_start_weekday)))),
        off_weekdays=off_weekdays,
        skipped_dates=skipped_dates,
        browser_preference=browser,
        login_override=str(raw.get("login_override", defaults.login_override)).strip(),
        sync_interval_sec=max(30, int(raw.get("sync_interval_sec", defaults.sync_interval_sec))),
        idle_alert_enabled=bool(raw.get("idle_alert_enabled", defaults.idle_alert_enabled)),
        idle_threshold_sec=max(5, int(raw.get("idle_threshold_sec", defaults.idle_threshold_sec))),
        idle_color_hex=str(raw.get("idle_color_hex", defaults.idle_color_hex)),
        idle_opacity=max(0.05, min(0.95, float(raw.get("idle_opacity", defaults.idle_opacity)))),
        idle_border_px=max(2, min(32, int(raw.get("idle_border_px", defaults.idle_border_px)))),
        idle_position=idle_pos,
        idle_sound_enabled=bool(raw.get("idle_sound_enabled", defaults.idle_sound_enabled)),
        idle_sound_preset=str(raw.get("idle_sound_preset", defaults.idle_sound_preset)),
        shortcut_binding=shortcut,
        onboarding_completed=bool(raw.get("onboarding_completed", defaults.onboarding_completed)),
        simulate_mode=bool(raw.get("simulate_mode", defaults.simulate_mode)),
        data_source=data_source,
    )


def save_config(cfg: AppConfig, path: Path | None = None) -> None:
    """Persist AppConfig atomically to disk."""
    target = path or default_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    payload = asdict(cfg)
    payload["off_weekdays"] = list(cfg.off_weekdays)
    payload["skipped_dates"] = list(cfg.skipped_dates)
    fd, tmp_name = tempfile.mkstemp(prefix=".config-", suffix=".json", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, sort_keys=True)
            fh.write("\n")
        os.replace(tmp_name, target)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
