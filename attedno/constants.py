"""Application constants, XDG paths, and Obsidian Liquid Glass design tokens."""

from __future__ import annotations

import os
from pathlib import Path

APP_ID = "ma.1337.attedno-widget"
APP_SLUG = "1337-attedno-widget"
APP_DISPLAY_NAME = "notch | 1337"
GITHUB_REPO = "1imaade/notch-1337"

CASABLANCA_TZ_NAME = "Africa/Casablanca"
ATTENDO_ROUNDING_OFFSET_SEC = 0  # Attendo records exact decimal hours (no 35-min rounding shortcut)
DEFAULT_PERIOD_TARGET_HOURS = 30.0
DEFAULT_DAILY_TARGET_MINUTES = 260  # 4h 20m fallback manual target
DEFAULT_SYNC_INTERVAL_SEC = 120
DEFAULT_IDLE_THRESHOLD_SEC = 270
DEFAULT_LOCK_FILE = "/run/42-lock/seat0.json"
LEGACY_LOCK_SQLITE = Path.home() / ".local/state/logged-time/history/locks.sqlite3"

ATTENDO_BASE_URL = "https://attendo.1337.ma"
ATTENDO_PROFILE_URL = f"{ATTENDO_BASE_URL}/students/profile"
ATTENDO_LOGIN_URL = f"{ATTENDO_BASE_URL}/students/login"
INTRA_PROFILE_URL = "https://profile.intra.42.fr/"
INTRA_STATS_URL_TMPL = "https://translate.intra.42.fr/users/{login}/locations_stats.json"


def xdg_config_dir() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME")
    root = Path(base) if base else Path.home() / ".config"
    return root / APP_SLUG


def xdg_data_dir() -> Path:
    base = os.environ.get("XDG_DATA_HOME")
    root = Path(base) if base else Path.home() / ".local" / "share"
    return root / APP_SLUG


def xdg_cache_dir() -> Path:
    base = os.environ.get("XDG_CACHE_HOME")
    root = Path(base) if base else Path.home() / ".cache"
    return root / APP_SLUG


# Obsidian Apple Liquid Glass design tokens
TOKENS = {
    "shell_bg": (18 / 255, 18 / 255, 22 / 255, 0.90),
    "shell_bg_css": "rgba(18, 18, 22, 0.90)",
    "card_bg": (1.0, 1.0, 1.0, 0.045),
    "card_bg_css": "rgba(255, 255, 255, 0.045)",
    "card_hover_css": "rgba(255, 255, 255, 0.075)",
    "border_top_css": "rgba(255, 255, 255, 0.28)",
    "border_side_css": "rgba(255, 255, 255, 0.09)",
    "border_bottom_css": "rgba(255, 255, 255, 0.06)",
    "text_primary": "#FFFFFF",
    "text_secondary": "rgba(255, 255, 255, 0.66)",
    "text_muted": "rgba(255, 255, 255, 0.44)",
    "mint": "#ACF0C9",
    "mint_deep": "#3D9268",
    "mint_rgb": (172 / 255, 240 / 255, 201 / 255),
    "amber": "#FBD876",
    "amber_rgb": (251 / 255, 216 / 255, 118 / 255),
    "sky": "#4FB3FF",
    "sky_rgb": (79 / 255, 179 / 255, 255 / 255),
    "lime": "#DEEAAA",
    "lime_rgb": (222 / 255, 234 / 255, 170 / 255),
    "danger": "#FF6B6B",
}
