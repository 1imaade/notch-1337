# 1337-attedno-widget

A standalone, zero-extension **GNOME Top Bar & Desktop Widget** for **1337 Attendo** and **42 Logtime** — built from zero.

This repository is currently a **documentation and architecture blueprint** so you can clone it on your laptop and implement each layer step by step without guessing how the OS, browser sessions, Attendo parsing, or GNOME Top Bar integration work.

---

## What the Widget Does

1. **Always-Visible Top-Bar Pill**: Lives directly inside the GNOME Top Bar (or as a floating pill on Wayland/desktop) displaying your live today logtime, circular progress ring, and predicted Goal Finish ETA (`→ HH:MM`).
2. **Real-Time Session & Lock Tracking**: Tracks active X11 workstation sessions and `ft_lock` intervals locally (`loginctl` + `/run/42-lock/seat0.json`) with 1-second precision and zero background web servers.
3. **Automatic 42 Intra & 1337 Attendo Sync**: Reads existing browser sessions (or uses a built-in login window) to fetch official Attendo 7-day period progress and 42 Intra daily hours over direct HTTPS.
4. **35-Minute Rounding & Smart Pacing**: Applies Attendo's rounding rule, subtracts locked durations, computes dynamic daily targets across remaining working days in your 7-day period, and estimates your exact finish clock time.
5. **Idle Warning & Liquid Glass UI**: Monitors global keyboard/mouse inactivity (`libXss` / Mutter DBus) and presents an Obsidian Liquid Glass dashboard with `Overview`, `Sessions`, and `Settings`.

---

## System Flow at a Glance

```text
+---------------------------+     +------------------------------+     +----------------------------+
|   Local OS Sources        |     |   Browser / Embedded Cookies |     |   Remote Portals (HTTPS)   |
| - loginctl (X11 session)  |     | - Chromium SQLite + Keyring  |     | - attendo.1337.ma/profile  |
| - /run/42-lock/seat0.json |     | - Firefox / Zen moz_cookies  |     | - translate.intra.42.fr    |
| - Local sessions.json     |     | - WebKit2 login fallback     |     |   (locations_stats.json)   |
+-------------+-------------+     +--------------+---------------+     +-------------+--------------+
              |                                  |                                   |
              +----------------------------------+-----------------------------------+
                                                 v
                            +----------------------------------------+
                            |   Calculation & Data Fusion Core       |
                            | - Net = Gross - Locked                 |
                            | - Africa/Casablanca campus clock       |
                            | - 35-min Attendo rounding rule         |
                            | - 7-day period pacing & Finish ETA     |
                            +--------------------+-------------------+
                                                 |
                                                 v
                            +----------------------------------------+
                            |   GTK3 + Cairo Desktop UI              |
                            | - X11 Override-Redirect Top Bar Pill   |
                            | - XInput2 Raw Root Input (Click/Drag)  |
                            | - Liquid Glass Popup & Animations      |
                            | - XScreenSaver/Mutter Idle Alert       |
                            +----------------------------------------+
```

---

## Documentation Inside This Repo

| Document | What It Covers |
| :--- | :--- |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Deep-dive technical specification of every subsystem: `loginctl`, lock interval merging, Chromium/Firefox cookie decryption, Attendo RSC HTML & Intra JSON endpoints, calculation formulas, X11 XInput2 top-bar input, idle detection, and `.pyz` packaging. |
| [docs/DESIGN_SPEC.md](docs/DESIGN_SPEC.md) | Complete UI/UX blueprint: Obsidian Apple Liquid Glass visual tokens, visual hierarchy, Top-Bar Pill states, Hero ring + sparkline layout, Bento cards, 7-day period dots, Settings/Sessions tabs, and animation timings. |

---

## Laptop Prerequisites (Ubuntu / Debian GNOME)

Before coding on your laptop, make sure your environment has:

- **Python 3.10+** (standard library handles HTTP, SQLite, JSON, `zipapp`, `zoneinfo`, `ctypes`, `threading`).
- **System GTK3 & GObject Introspection bindings**:
  - `python3-gi`, `python3-gi-cairo`, `gir1.2-gtk-3.0`
  - `gir1.2-webkit2-4.1` (or `4.0`) for the optional built-in login window
- **X11 Runtime Libraries** (present by default on Ubuntu X11):
  - `libX11.so.6` and `libXi.so.6` (for Top-Bar click/drag capture and fullscreen detection)
  - `libXss.so.1` (for global idle detection; falls back to GNOME Mutter DBus automatically)
- **Cookie Decryption**:
  - `python3-cryptography` and `python3-secretstorage` (typically preinstalled on Ubuntu desktop; used only for decrypting Chromium cookies from GNOME Keyring with zero `pip install` needed).

---

## Step-by-Step Build Roadmap (On Your Laptop)

1. **Clone the repository**
   ```bash
   git clone https://github.com/1imaade/1337-attedno-widget.git
   cd 1337-attedno-widget
   ```

2. **Phase 1 — Domain Models & Calculation Core**
   - Define immutable snapshot models for local sessions, lock intervals, linked portal data, and user configuration.
   - Implement `Africa/Casablanca` timezone helpers, `35-minute` rounding math, interval clipping/merging, and ETA pacing.
   - Write unit tests first for rounding, midnight rollovers, and period fusion (runs on any laptop without 1337 campus hardware).

3. **Phase 2 — Local Session & Lock Tracker**
   - Query `loginctl` for the active graphical X11 session start time.
   - Parse `/run/42-lock/seat0.json` for active lock status and lock intervals, persisting history into a local JSON ledger so restarts do not lose prior sessions.
   - Add a **simulation mode / mock fixture** flag so you can develop UI and math comfortably on your personal laptop away from campus.

4. **Phase 3 — 1337 Attendo & 42 Intra Linker**
   - Implement read-only cookie extraction for Firefox forks (`moz_cookies`) and Chromium browsers (`AES-128-CBC` with Safe Storage secret + DB v24 host-hash stripping).
   - Build direct HTTPS clients for Attendo's profile HTML (parsing Next.js RSC stream + visible target) and Intra's `locations_stats.json`.
   - Add the fallback **WebKit2** sign-in window so any browser works even without keyring cookie reading.

5. **Phase 4 — GTK3 + Cairo UI & Top-Bar Integration**
   - Build the RGBA transparent `PillWindow` (`TOPLEVEL` floating first, then `POPUP` + X11 `XInput2` raw root listener for GNOME Top Bar mode).
   - Build custom Cairo widgets (rings, sparkline, 7-day dots, vector glyphs) and the `PopupWindow` cards with entrance animations and `Gtk.Stack` crossfades.
   - Add `SettingsWindow`, `HistoryWindow`, `IdleFlashOverlay`, and i18n (`EN` / `FR` / `AR`).

6. **Phase 5 — Packaging & Autostart**
   - Package the source tree into a standalone bytecode `.pyz` bundle with `zipapp`.
   - Generate `~/.local/share/applications/` and `~/.config/autostart/` `.desktop` entries so the widget launches automatically on login.
