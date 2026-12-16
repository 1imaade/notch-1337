# notch | 1337

A **minimalist SwiftUI-inspired Dynamic Notch & GNOME Top-Bar indicator** for **1337 Attendo** and **42 Logtime** — living natively in your desktop session on **both Wayland and X11** (including GNOME 42–51).

## One-Line Install from GitHub

```bash
curl -fsSL https://raw.githubusercontent.com/1imaade/notch-1337/main/install.sh | bash
```

Or clone and install manually:

```bash
git clone https://github.com/1imaade/notch-1337.git
cd notch-1337
python3 scripts/build_pyz.py
python3 -m attedno --install
```

Once installed, `attedno.service` starts automatically in your session. Press **`Alt + Space`** (or click the top-center Notch pill) to open it.

## Architecture

1. **Python Background Engine + Session DBus (`org.attedno.Service`)**:
   - Tracks live workstation sessions (`loginctl`) and campus `ft_lock` intervals (`/run/42-lock/seat0.json`) into an `fcntl`-locked local ledger.
   - Syncs 1337 Attendo (active counted-day period, live estimation minus lock time, student name, promo, and campus: Rabat / Benguerir / Khouribga / Tetouan) and 42 Intra directly over HTTPS using browser cookies or built-in WebKit2 sign-in.
   - Applies `Africa/Casablanca` timezone boundaries, Attendo's 35-minute rounding rule, and dynamic daily pacing + Finish ETA.
2. **Native GNOME Shell Extension (`extension/attedno@1337.ma`) + X11 Top-Bar Notch Pill**:
   - Integrates directly into GNOME's top bar (`GNOME 45–51`, and auto-adapted for `42–44` on install).
   - Automatically displays a sleek GTK3 Dynamic Notch pill at the top edge on GNOME 42 / admin-locked workstations, hiding cleanly whenever the Notch sheet opens.

## Development & Testing

```bash
# Run in Demo / Simulation Mode (off-campus testing)
python3 -m attedno --simulate

# Build Standalone .pyz Bundle & Run Tests
python3 scripts/build_pyz.py
python3 -m pytest -v
```
