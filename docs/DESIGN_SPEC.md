# UI & Visual Brand Specification

Cohesive **Smoked Obsidian & Warm Copper Frosted Glass** interface across both the native GNOME Shell Top-Bar Extension (`extension/attedno@1337.ma`) and the GTK3 + Cairo popover (`attedno/ui/brand_kit.py` & `attedno/ui/minimal_popover.py`).

---

## 1. Visual Language & Tokens

- **Surface**: Smoked translucent obsidian with subtle slate-to-copper gradient (`rgba(56, 74, 92, 0.34)` → `rgba(84, 42, 18, 0.42)`), `26px` rounded outer shell, `1px` crisp rim highlight (`rgba(255, 255, 255, 0.14)`).
- **Palette**:
  - Coral / Burnt Orange `#FF6B35` — Vertical tick-ruler progress & elevated Today dot
  - Warm Amber `#F5B041` — Outer period gauge arc, session badge, lock warning
  - Vibrant Magenta `#E05CE0` — Inner daily pace gauge arc & locked-today badge
  - Mint `#34D399` — Goal-reached state
  - Electric Sky `#4FB3FF` — Portal link & session row badges

---

## 2. Top-Bar & Expanded Views

1. **GNOME Top-Bar Strip (`Main.panel`)**:
   - Lives directly beside Battery/Quick Settings (`right`, index `0`) or Clock (`center`, index `1`).
   - Minimalist `14px` Cairo progress ring + tabular `HH:MM` + optional `→ HH:MM` ETA.
2. **`Now` View**:
   - Centered `[Now | Stats | Sessions]` pill switcher flanked by circular `Refresh` and `Settings` icon buttons.
   - Centered hero `HH:MM:SS` clock + `Finish → HH:MM` & `Off Today` pill buttons.
   - **Vertical Tick-Ruler (`TickRulerMeter`)**: 26 vertical pill ticks with edge fade and `0h / mid / target` marks.
   - **Tactile Capsule Slider (`CapsuleFillBar`)**: Translucent fill capsule with vertical white hairline thumb (`|`).
   - **Elevated 7-Day Squircle Strip (`ElevatedWeekStrip`)**: Today's squircle is elevated taller with a live coral dot (`●`).
   - **Frosted List Rows**: Colored circular icon badges for `Current Session`, `Locked`, and `42 Intra · Attendo`.
3. **`Stats` View**:
   - Period range pill + **Concentric Dual-Arc Gauge (`DualArcGauge`)** with dotted outer halo, amber period arc, and magenta daily-pace arc.
   - **2×2 Frosted Micro-Chart Cards (`MicroVisual`)**: `Period Net` (vertical bars), `Today Credited` (dot-tipped wave), `Remaining` (5-dot stepper), and `This Month` (dot matrix).
4. **`Sessions` View**:
   - `This Week` / `This Month` summary + frosted session list rows.
