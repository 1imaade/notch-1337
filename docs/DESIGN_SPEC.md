# UI & Visual Design Specification

Design blueprint for building a clean, hierarchical **Obsidian Apple Liquid Glass** interface in GTK3 + Cairo from scratch.

---

## 1. Visual Design Principles

1. **Important Information First**: Today's live elapsed clock (`HH:MM:SS`), remaining target, and Goal Finish ETA dominate the top of the card; secondary breakdowns (`Current Session`, `Locked`, `Attendo Period`, `Sync`) sit neatly in scannable bento tiers below.
2. **One Fact per Slot**: Avoid repeating the same metric across multiple headers, pills, and cards. Each module has a single responsibility.
3. **Obsidian Liquid Glass in GTK3**:
   - GTK3 does **not** support CSS `backdrop-filter: blur(...)`.
   - Achieve authentic dark glass depth by layering:
     - **Base translucent obsidian tint**: `rgba(20, 20, 26, 0.88)` (cards `rgba(255, 255, 255, 0.045)`).
     - **Top-down specular sheen**: CSS `linear-gradient` from `rgba(255, 255, 255, 0.09)` at 0% down to transparent.
     - **Crisp top edge catchlight**: brighter `border-top-color` (`rgba(255, 255, 255, 0.22–0.34)`) and `inset 0 1px 0` box-shadow, paired with darker side/bottom borders (`rgba(255, 255, 255, 0.06–0.12)`).

---

## 2. Semantic Color Tokens

| Role | Color / Hex | Usage |
| :--- | :--- | :--- |
| **Canvas / Outer Shell** | `rgba(18, 18, 22, 0.90)` | Main popup card & pill glass background |
| **Inner Bento Card** | `rgba(255, 255, 255, 0.045)` | Session, Locked, and Attendo Period cards |
| **Primary Text** | `#FFFFFF` | Main clocks, percentages, active nav text |
| **Secondary Text** | `rgba(255, 255, 255, 0.55–0.72)` | Subtitles, labels, period ranges |
| **Active / Mint Accent** | `#ACF0C9` / `#3D9268` | Active tracking dot, play tile tint, goal-done glow |
| **Locked / Amber Accent** | `#FBD876` | Workstation locked pill state, lock tile & timer |
| **Info / Sky Accent** | `#4FB3FF` | Active pill ring/bar state, update notifications |
| **Off-Day / Soft Lime** | `#DEEAAA` | Marked rest / skipped day indicator |

---

## 3. Window & Component Anatomy

### 3.1 Top-Bar Pill (`PillWindow`)
- **Geometry**: Compact horizontal capsule (`border-radius: 999px`) fitted inside the GNOME top bar height (`~26–28px` pill inside `28–32px` panel).
- **Content**:
  - Left: `16px` Cairo micro progress ring (`ProgressRing`).
  - Center: Monospace `HH:MM:SS` live timer + optional compact ETA (`→ HH:MM`) when active.
  - Optional badge: `Locked | HH:MM:SS` (amber), `Done | HH:MM:SS ✓` (mint), or `↑ vX.Y.Z` when an update exists.
- **Interactions**:
  - Left click -> toggle Popup anchored beneath the pill (clamped to screen bounds, flipping above if near bottom).
  - Horizontal drag -> move along top bar and persist X offset.
  - Right click -> open Settings.

### 3.2 Popup Window (`PopupWindow`)
Fixed comfortable width (~`436px`), unresizable, closes cleanly on `Escape` or outside focus loss.

1. **Header Bar**:
   - Left: rounded `36×36px` glass icon tile (activity bars glyph).
   - Title stack: `Logtime` (title) + `login · <user>` (subtitle).
   - Right: `36×36px` circular Refresh icon button (triggers rotating spin feedback on click).

2. **Tab Stack (`Overview` | `Sessions` | `Settings`)**:
   - Floating bottom capsule dock with 3 equal segments (`Overview` & `Sessions` switch the `Gtk.Stack`; `Settings` opens the settings window).

3. **Overview Page Tiers**:
   - **Hero Today Section (Borderless 2-Column)**:
     - **Left Column**: `164px` circular progress ring (`LargeProgressRing` with subtle specular gradient stroke + glowing tip) enclosing `21.5px` monospace `HH:MM:SS` and `"Today"` caption with generous internal padding.
     - **Right Column**:
       - Status dot + label (`On Track`, `Locked`, `Goal Done`, or `Off Day`).
       - Daily progress summary (`Xh YYm of Ah BBm`).
       - Frosted **ETA Pill** (`clock` glyph + `→ HH:MM` finish time, or `✓ HH:MM` when completed).
       - Smooth **Daily Activity Sparkline** (`56px` high Cairo area curve with subtle fill gradient and glowing live end dot).
   - **Bento Metrics Row (2 Equal Side-by-Side Glass Cards)**:
     - **Left (`Current Session`)**: `38×38px` mint-tinted glass play-icon tile + label + live `HH:MM:SS`.
     - **Right (`Locked`)**: `38×38px` amber-tinted glass lock-icon tile + label + today's `HH:MM:SS` locked sum.
   - **Attendo Period Card**:
     - Header row: calendar glyph + `Attendo Period · MM-DD to MM-DD` on left, bold `%` on right.
     - Full-width monochrome luminous progress bar (`8px` height, transitions to mint gradient at 100%).
     - Sub-row: `Xh YYm / 30h` on left, remaining hours on right.
     - **7-Day Indicator Bar (`CountedDaysBar`)**: 7 evenly spaced numbered nodes (`1`–`7`) showing completed/recorded days (luminous white dot), current active day (ringed halo dot), future days (dim dot), and skipped/off-days (muted marker).
   - **Bottom Account Sync Strip**:
     - Divided horizontal glass strip for **42 Intra** (today total + link button/chevron) and **1337 Attendo** (period total + link button/chevron).

4. **Sessions Page**:
   - Two compact summary cards (`This Week`, `This Month`).
   - Scrollable recent sessions list (`~185–235px` height so switching tabs stays visually balanced) with date, session duration, and locked breakdown.
   - Full History button launching `HistoryWindow`.

5. **Settings & Secondary Windows**:
   - **Settings**: Clean categorized tabs/sections for General (Language `EN`/`FR`/`AR` with full RTL mirror, Top-Bar Mode, Pin Position, Autostart), Targets (Period Hours, Daily Manual vs. Auto Pacing, Weekly Off-Days & Date Skips), Alerts (Idle Flash Threshold, Overlay Color/Opacity/Size/Position, Sound Presets), Linked Accounts (Browser selector, Embedded Sign-In button, Sync status), and About (version, Quick Guide, Reload, Quit).
   - **Onboarding Quick Guide**: 4-step walkthrough shown only on first launch.

---

## 4. Motion & Transitions Checklist

Keep all animations lightweight, timer-safe (disconnected on `hide`/`destroy`), and smooth at 60fps (`16ms` `GLib.timeout_add` ticks with cubic ease-out):

1. **Popup Entrance**: Fade opacity `0.0 → 1.0` over `160ms` when toggling the popup open.
2. **Hero Reveal**: Sweep the large circular progress ring (`~420ms`) and reveal the activity sparkline curve (`~400ms`) smoothly on popup open.
3. **Smooth Progress Arcs**: Animate ring progress changes whenever synced values jump noticeably (`>= 2.5%`).
4. **Tab Crossfade**: Set `Gtk.Stack` transition to `CROSSFADE` (`180ms`) between `Overview` and `Sessions`.
5. **Interactive Feedback**:
   - GTK3 CSS `transition: background-color 160ms ease, border-color 160ms ease, color 160ms ease;` on pills, icon buttons, nav segments, and sync buttons.
   - `440ms` full 360° eased rotation on the Cairo Refresh vector icon when clicked.
