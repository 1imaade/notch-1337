# 1337-attedno-widget

A **minimalist SwiftUI-inspired GNOME Top-Bar indicator** for **1337 Attendo** and **42 Logtime** — living natively inside the top bar right next to the clock, Wi-Fi, and battery icons on **both Wayland and X11**.

## Architecture

1. **Python Background Engine + Session DBus (`ma.1337.Attendo`)**:
   - Tracks live workstation sessions (`loginctl`) and campus `ft_lock` intervals (`/run/42-lock/seat0.json`) into an `fcntl`-locked local ledger.
   - Decrypts browser cookies read-only (Firefox/Zen/LibreWolf & Chromium GNOME Keyring DB v24+) or uses built-in WebKit2 sign-in to sync 42 Intra and 1337 Attendo directly over HTTPS.
   - Applies `Africa/Casablanca` timezone boundaries, Attendo's 35-minute rounding rule, and dynamic daily pacing + Finish ETA.
2. **Native GNOME Shell Top-Bar Extension (`extension/attedno@1337.ma`)**:
   - Places a crisp 14px progress ring + tabular clock directly in GNOME's top panel (`right` next to Battery/System icons, or `center` next to the Clock) with a clean minimalist dropdown popover (`GNOME 45–51`).
3. **Instant AppIndicator3 Top-Bar Fallback**:
   - Automatically displays the live ring + `HH:MM · → ETA` right next to Battery/System icons via `ubuntu-appindicators` whenever the GNOME Shell extension is not yet active (e.g. before logging out/in after first install), hiding automatically once the native extension connects over DBus.

## Quick Start

1. **Install native GNOME Top-Bar extension & autostart:**
   ```bash
   python3 -m attedno --install
   ```
   *(On Wayland, log out and back in once for GNOME Shell to load the new extension; until then, `AppIndicator3` displays it in the top bar right away!)*

2. **Run in Demo / Simulation Mode (off-campus testing):**
   ```bash
   python3 -m attedno --simulate
   ```

3. **Run on 1337 Campus Workstation:**
   ```bash
   python3 -m attedno
   ```

4. **Build Standalone `.pyz` Bundle & Run Tests:**
   ```bash
   python3 scripts/build_pyz.py
   python3 -m pytest -v
   ```
