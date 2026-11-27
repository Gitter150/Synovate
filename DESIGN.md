# Synovate — Design System (`DESIGN.md`)

## Visual World: Obsidian & NeonGlyphs

An academic research and synopsis assessment workspace built on a **deep obsidian-indigo ground (`#070913`)**, **crisp ice-white ink (`#eef4fb`)**, and an interactive 3D **`NeonGlyphs`** symbolic field (`#a6f3fa`, `#ea6fe0`, `#6fd6f7`, `#d351b6`, `#5aaef0`).

- **Persuade surface (`/`)**: Two-column editorial thesis and numbered manifest (`01`–`04`) separated by a hairline rule over the live `NeonGlyphs` 3D perspective canvas. The brand mark (`Synovate`) is set in `Playball` as a display signature; structural headings use `Georgia` serif; UI controls and body prose use the system sans stack.
- **Operate surface (`/extract`)**: High-clarity workspace with solid opaque panels (`#0e1324`, `#141b33`) over the dimmed `NeonGlyphs` field, a three-zone top bar (`← Back | EVALUATE`, centered brand mark, `Evaluations` + `New evaluation`), asymmetric `1.65fr / 1fr` submission and readiness layout, and structured evidence-traceable report views.
- **Signature interaction & transition**: `NeonGlyphs` (`src/synovate/static/NeonGlyphs.js`) renders 3D tilted, swaying, chromatic-aberrated academic/symbolic glyphs with mouse parallax and click-burst waves. Navigating to `/extract` triggers `triggerWarp()` alongside a 580ms `cubic-bezier(0.16, 1, 0.3, 1)` scale/blur/opacity cross-transition (bypassed under `prefers-reduced-motion`).

## Color Tokens

| Token | Value | Role |
| --- | --- | --- |
| `--ground` | `#070913` | Page background |
| `--surface` | `#0e1324` | Primary card / panel ground |
| `--surface-2` | `#141b33` | Elevated / aside panel ground |
| `--rule` | `#1e2845` | Hairline borders and dividers |
| `--rule-2` | `#2c3a62` | Emphasized borders |
| `--ink` | `#eef4fb` | Primary ice-white text |
| `--ink-2` | `#b4c2d9` | Secondary text |
| `--ink-3` | `#8c9bb8` | Tertiary / caption text (≥ 4.5:1 on ground & surface) |
| `--ink-inv` | `#070913` | High-contrast ink on filled `--accent` buttons |
| `--accent` | `#6fd6f7` | Primary ice-cyan action fill & accent |
| `--accent-2` | `#a6f3fa` | Hover / active bright cyan |
| `--orchid` | `#ea6fe0` | Secondary NeonGlyphs orchid highlight (`::selection`) |
| `--positive` | `#34d399` | Sound / supported tone |
| `--caution` | `#f5b942` | Needs revision / overlap tone |
| `--critical` | `#f87171` | Major defect / error tone |
| `--neutral` | `#8c9bb8` | Unresolved / neutral tone |

## Typography

- **Display mark**: `Playball` (self-hosted `/assets/playball-regular.ttf`) — reserved strictly for `.hero-title`, `.brand-pill`, `.pill-logo-mini`, and `.footer-brand`.
- **Headings (`h1`, `h2`) & numeric stats**: `Georgia, "Times New Roman", serif` with tight negative tracking (`-0.022em` / `-0.018em`).
- **Body & UI**: `"Segoe UI", system-ui, sans-serif` at `15px/1.65`.
- **Monospace**: `"Cascadia Code", "Fira Code", "Consolas", monospace` for `NeonGlyphs`, manifest index numbers (`01`–`04`), and code/data only.
