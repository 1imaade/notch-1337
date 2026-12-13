# Technical Architecture & Implementation Spec

This document explains **every mechanism** required to make `1337-attedno-widget` work cleanly from zero as a standalone Linux desktop application with no local backend server and no GNOME Shell extensions.

---

## 1. Local OS Session & Lock Tracking

### 1.1 Active Graphical Session Discovery (`loginctl`)
To know when the user logged into their current workstation session without relying solely on widget uptime:
1. Query the seat's active session ID via `loginctl show-seat seat0 -p ActiveSession --value`.
2. Also scan `loginctl list-sessions --no-legend` for rows matching the current username as a fallback.
3. Inspect candidate sessions via `loginctl show-session <id>` asking for: `Id`, `Name`, `User`, `Class`, `Type`, `State`, `Active`, `Timestamp`, `Seat`, `LockedHint`.
4. Accept the session when:
   - `Name == current_username` and `User == str(uid)`
   - `Class == "user"` and `Type == "x11"` (or Wayland when running in floating mode)
   - `State` is `active`, `online`, or `closing`
5. Parse `Timestamp` (e.g., `Tue 2026-11-17 09:45:30 +00`) into a Unix timestamp representing `session_start`.

### 1.2 Campus Lock State (`/run/42-lock/seat0.json`)
On 1337/42 Linux workstations, `ft_lock` writes live seat lock metadata to `/run/42-lock/seat0.json`.

- **Expected JSON fields**:
  - `username` (string) & `uid` (int) — must match the current user so stale data from another student is ignored.
  - `session` (string) — must match the active `loginctl` session ID.
  - `locked` (boolean) — `true` while the workstation screen is currently locked.
  - `intervals` (list of `[start_ts, end_ts_or_null]`) — each lock period since session start; `end_ts = null` means the lock is still ongoing.

### 1.3 Persistent Local Ledger & History Merging
Because `/run/42-lock/seat0.json` only holds the current seat session and the user may restart the widget mid-day:
- Maintain a persistent JSON ledger at `~/.local/share/<app-name>/sessions.json` guarded by an advisory file lock (`fcntl`).
- Record each session by `(host, session_id, start_ts)` with `last_seen_ts` and merged lock intervals.
- **Interval merging rules**:
  - Clip every lock interval against `[session_start, now_ts]`.
  - Deduplicate intervals whose start timestamps match within `~1.5s`, extending `end_ts` when the lock closes.
  - Before summing, sort and merge overlapping lock intervals so double-counting never happens.
- **Net time formula for any window (`today`, `period`, `week`, `month`)**:
  - `gross_seconds` = merged duration of all recorded sessions overlapping the window.
  - `locked_seconds` = merged duration of all lock intervals clipped inside those sessions and the window.
  - `net_seconds = max(0, gross_seconds - locked_seconds)`.
- **Optional compatibility**: You can also read existing SQLite lock archives (`~/.local/state/logged-time/history/locks.sqlite3`) read-only to backfill older sessions in the selected period.

---

## 2. Browser Cookie Sync & Direct HTTPS Portals

The widget fetches **42 Intra** and **1337 Attendo** directly over HTTPS using the user's browser session cookies — zero external proxy servers needed.

### 2.1 Firefox & Forks (`moz_cookies`)
Search `profiles.ini` and `*.default*` directories across `~/.mozilla/firefox`, `$XDG_CONFIG_HOME/mozilla/firefox`, Snap, Flatpak, Zen (`.zen`), LibreWolf, Floorp, and Waterfox:
- Open `cookies.sqlite` read-only (`?mode=ro`; if locked by the browser, copy the DB + `-wal` file to a temp directory first).
- Query `moz_cookies` (`host`, `path`, `isSecure`, `expiry`, `name`, `value`) matching domain suffixes `attendo.1337.ma` and `intra.42.fr`, ignoring expired rows.

### 2.2 Chromium Family (`Cookies` SQLite + GNOME Keyring)
Search `Default` and `Profile *` folders across Brave, Chrome, Chromium, Vivaldi, Opera, and Edge (standard, Snap, and Flatpak config roots):
1. Query the system SecretService / GNOME Keyring via `secretstorage` for the browser's safe-storage secret (e.g., `"Brave Safe Storage"`, `"Chrome Safe Storage"`). If locked or absent, fall back to Chromium's legacy password `b"peanuts"`.
2. Derive the 16-byte AES key with `PBKDF2-HMAC-SHA1(secret, b"saltysalt", iterations=1, dklen=16)`.
3. Read `meta` table `version` (`db_version`) and rows from `cookies`.
4. For encrypted values prefixed with `v10` or `v11`:
   - Decrypt ciphertext using **AES-128-CBC** with an IV of 16 space bytes (`0x20 * 16`) and remove PKCS#7 padding.
   - **Critical Chromium >= 130 / DB v24+ detail**: When `db_version >= 24`, Chromium prepends a **32-byte SHA-256 digest of the host key** to the plaintext before padding. Strip the first 32 bytes before UTF-8 decoding!
   - Reject decoded values containing non-printable ASCII characters.

### 2.3 Universal Fallback: Built-In WebKit2 Sign-In Window
For users whose keyring is locked or who prefer an isolated sign-in:
- Open a `WebKit2.WebView` window pointed at `https://attendo.1337.ma/students/login` and `https://profile.intra.42.fr/`.
- Detect successful login via URI changes (non-login Intra page, or Attendo URL leaving `/students/login`).
- Read cookies from `WebKit2.CookieManager` and store needed tokens (`student_token` for Attendo, `_intra_42_session_production` for Intra) into an app-local SQLite cookie store (`web_cookies.sqlite`) for future silent syncs.

### 2.4 Portal Endpoints & Parsing

| Service | Endpoint & Headers | Response & Extracted Fields |
| :--- | :--- | :--- |
| **1337 Attendo** | `GET https://attendo.1337.ma/students/profile`<br>Cookie: `student_token=<token>`<br>Disallow redirects (a redirect to `/students/login` means expired session). | HTML containing Next.js RSC scripts (`self.__next_f.push(...)`).<br>Extract:<br>• `"login"` string<br>• `"todayHoursEstimation"` (`"HH:MM"` string or `null`)<br>• `"todayHours"` (recorded float hours)<br>• Period objects containing `"weekStart"`, `"weekEnd"`, `"total"`, and `"daily"` array<br>• Visible page text matching `"Attendance target <N>h per counted-day period"` |
| **42 Intra** | `GET https://translate.intra.42.fr/users/<login>/locations_stats.json`<br>Cookie: `_intra_42_session_production=<val>`<br>Headers: `Origin` and `Referer` set to `https://profile.intra.42.fr` | JSON object mapping `"YYYY-MM-DD"` keys to `"HH:MM:SS"` cumulative daily gross duration strings. |

All network syncs must run on a background `threading.Thread` and dispatch results back to the GTK main loop via `GLib.idle_add`.

---

## 3. Calculation & Data Fusion Rules

### 3.1 Campus Timezone
All day boundaries, `today` ISO dates, midnight splits, and ETA clocks must use **`Africa/Casablanca`** (`zoneinfo.ZoneInfo`).

### 3.2 Attendo 35-Minute Rounding Rule
Attendo credits a full hour once a day reaches **35 minutes past the hour** (`25 minutes` = `1500 seconds` offset):
- **Required active seconds to hit a daily target $T_{\text{sec}}$**:
  $$\text{required} = \max(0,\; T_{\text{sec}} - 1500)$$
- **Remaining seconds**:
  $$\text{remaining} = \max(0,\; \text{required} - \text{logged})$$
- **Minutes left & Reached check**:
  $$\text{minutes\_left} = \lceil \text{remaining} / 60 \rceil,\quad \text{reached} = (\text{minutes\_left} == 0)$$
- **Expected recorded integer hours on Attendo**:
  $$\text{recorded\_hours} = \lfloor (\text{logged} + 1500) / 3600 \rfloor$$

### 3.3 Fusing Local + 42 Intra + 1337 Attendo
Local session data ticks live every second, while Intra/Attendo sync periodically (e.g., every 120s):
1. **Today Gross**: Start with `local_today_gross`. If Intra is linked, take `max(local_gross, intra_today + elapsed_since_last_sync)` (capped safely when session is live). Otherwise fall back to `attendo_live_estimate`.
2. **Today Net**: `max(0, gross - local_today_locked)`. Never drop below `attendo_recorded_today` if Intra is unlinked.
3. **7-Day Period Net**:
   - Use Attendo's `current_period` bounds (`weekStart`..`weekEnd`) when linked; otherwise infer the 7-day window from previous period end or user-configured period start weekday.
   - Sum prior days in the period from Attendo's `daily` list (`date < today`), then add `max(fused_today_net, attendo_recorded_today)` for today.

### 3.4 Dynamic Daily Target & Finish ETA
- **Auto mode**:
  1. Compute remaining period hours: `max(0, target_period_hours - prior_days_hours)`.
  2. Count remaining non-skipped working days from `today` through `period_end` (excluding user-configured weekly off-days and explicit skipped dates).
  3. Divide remaining period hours evenly across remaining working days (if today is marked off/skipped, show `Off Day` state).
- **Manual mode**: Use user's fixed daily minutes target (except on marked off-days).
- **Finish ETA**: When actively tracking (`not locked` and `not done`), `ETA = now + remaining_seconds`, displayed in 24-hour `HH:MM`.

---

## 4. GNOME Top-Bar Integration (X11 vs. Wayland)

On GNOME Shell, normal windows cannot sit inside the top bar because the window manager constrains them below the panel workarea.

### 4.1 How Top-Bar Mode Works on X11
1. Create the pill as `Gtk.WindowType.POPUP` (an X11 `override-redirect` window) with an RGBA visual (`screen.get_rgba_visual()`) so rounded glass corners render cleanly over the panel.
2. Position it vertically centered inside the GNOME panel strip (`panel_height` inferred from `monitor.get_workarea().y - monitor.get_geometry().y`, defaulting to `~28–32px`), avoiding top-bar icons/clock and clamping inside the monitor width.
3. **Solving the Mutter Input Problem**: Although an override-redirect window draws *above* the GNOME top bar, Mutter's Composite Overlay Window intercepts pointer clicks inside the top panel strip (`y < panel_height`).
   - Load `libX11.so.6` and `libXi.so.6` via `ctypes`.
   - Select **XInput2** raw events (`XI_RAW_BUTTON_PRESS`, `XI_RAW_BUTTON_RELEASE`, `XI_RAW_MOTION`) on the root window (`XI_ALL_MASTER_DEVICES`).
   - Watch the X11 connection file descriptor inside GLib (`GLib.io_add_watch`).
   - Query current pointer position/button mask (`XQueryPointer`) and compare against the pill's screen bounding box (`x, y, w, h`) to handle:
     - **Left-click** -> toggle Overview popup (unless moved past a ~5px drag threshold).
     - **Left-drag** -> slide pill horizontally along the top bar and save X-offset (unless pinned).
     - **Right-click** -> open Settings window.
     - **Hover tracking** -> apply hover glass highlight class.

### 4.2 Fullscreen Auto-Hide
Poll active window / `_NET_WM_STATE` atoms on X11 (`_NET_ACTIVE_WINDOW` -> `_NET_WM_STATE_FULLSCREEN`). When a fullscreen app (video, game, presentation) covers the pill's monitor, temporarily hide the pill and popups, restoring them immediately when leaving fullscreen.

### 4.3 Wayland / Floating Fallback
When `XDG_SESSION_TYPE == "wayland"` (or when Top-Bar Mode is disabled):
- Use `Gtk.WindowType.TOPLEVEL` with `set_decorated(False)`, `set_keep_above(True)`, and standard GTK `button-press-event` / `motion-notify-event` so the pill floats freely anywhere on the screen.

---

## 5. Global Idle Monitor & Alert Overlay

To warn the student before campus `ft_lock` locks the workstation (or before inactivity hurts logtime):
1. **System idle measurement**:
   - First try **X11 ScreenSaver** (`libXss.so.1` -> `XScreenSaverQueryInfo` -> `idle / 1000.0`).
   - Fallback to **GNOME Mutter DBus**: call `org.gnome.Mutter.IdleMonitor.GetIdletime` on `/org/gnome/Mutter/IdleMonitor/Core`.
   - Also combine with `min(system_idle, monotonic_idle_from_input_events)`.
2. **Threshold trigger**:
   - When the session is active (unlocked) and `idle_seconds >= configured_threshold` (default `270s`):
     - Show a click-through / edge-glow warning overlay (`IdleFlashOverlay`) pulsing at `450ms` intervals with configurable color, opacity, size, and position.
     - Optionally trigger an audio cue (`canberra-gtk-play` / `paplay` / synthesized alert tone) repeating gently every ~12s until activity resumes.

---

## 6. Packaging, Installation & Updates

1. **Zero-source single-file bundle (`.pyz`)**:
   - Compile package modules into `.pyc` bytecode and pack them with `assets/` inside an executable Python `zipapp` (`#!/usr/bin/env python3`).
   - At runtime, if running from inside a `.pyz` archive, extract `assets/` lazily into `~/.local/share/<app-name>/assets/`.
2. **Desktop Entry & Autostart**:
   - Write an XDG desktop entry to `~/.local/share/applications/` and copy it to `~/.config/autostart/` with `X-GNOME-Autostart-enabled=true`.
   - Run `desktop-file-validate` if present.
3. **Self-Update Loop**:
   - Periodically check GitHub Releases API (`/repos/<owner>/<repo>/releases/latest`) in the background.
   - Compare semantic versions; if newer, show a subtle update badge on the pill and inside the popup, verify downloaded `.pyz` integrity before swapping the binary atomically and relaunching.
