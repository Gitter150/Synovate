# Synovate — Design System (`DESIGN.md`)

## Visual World: Archival Ink

An academic research and synopsis assessment workspace built around **deep slate ground (`#0e1117`)**, **warm parchment ink (`#e8e4d9`)**, and a single committed **verdigris accent (`#2d9b7f`)**.

- **Persuade surface (`/`)**: Two-column editorial thesis and numbered manifest (`01`–`04`) separated by a hairline rule. The brand mark (`Synovate`) is set in `Playball` as a display signature; all structural headings use `Georgia` serif; UI controls and body prose use the system sans stack.
- **Operate surface (`/extract`)**: High-clarity workspace with a three-zone top bar (`← Back | EVALUATE`, centered brand mark, `Evaluations` + `New evaluation`), asymmetric `1.65fr / 1fr` submission and readiness layout, and structured evidence-traceable report views.
- **Signature interaction**: Smooth, solid warm-parchment sheet (`#e8e4d9` with `#2d9b7f` ruled bars) on `#paper-canvas` that disintegrates into fine sand particles on cursor movement and reconstructs the evaluation interface during the 7-second `Start evaluation` transition (skippable via click/Esc/Enter/Space and bypassed under `prefers-reduced-motion`).

## Color Tokens

| Token | Value | Role |
| --- | --- | --- |
| `--ground` | `#0e1117` | Page background |
| `--surface` | `#161c27` | Primary card / panel ground |
| `--surface-2` | `#1c2436` | Elevated / aside panel ground |
| `--rule` | `#242f42` | Hairline borders and dividers |
| `--rule-2` | `#2e3d56` | Emphasized borders |
| `--ink` | `#e8e4d9` | Primary parchment text |
| `--ink-2` | `#b8b2a6` | Secondary text |
| `--ink-3` | `#928c84` | Tertiary / caption text (≥ 4.5:1 on ground & surface) |
| `--ink-inv` | `#0e1117` | High-contrast ink on filled `--accent` buttons |
| `--accent` | `#2d9b7f` | Primary verdigris action fill & accent |
| `--accent-2` | `#37b894` | Hover / active verdigris |
| `--positive` | `#34c48a` | Sound / supported tone |
| `--caution` | `#d4a44c` | Needs revision / overlap tone |
| `--critical` | `#c0433c` | Major defect / error tone |
| `--neutral` | `#7a8ba8` | Unresolved / neutral tone |

## Typography

- **Display mark**: `Playball` (self-hosted `/assets/playball-regular.ttf`) — reserved strictly for `.hero-title`, `.brand-pill`, `.pill-logo-mini`, and `.footer-brand`.
- **Headings (`h1`, `h2`) & numeric stats**: `Georgia, "Times New Roman", serif` with tight negative tracking (`-0.022em` / `-0.018em`).
- **Body & UI**: `"Segoe UI", system-ui, sans-serif` at `15px/1.65`.
- **Monospace**: `"Cascadia Code", "Fira Code", "Consolas", monospace` for manifest index numbers (`01`–`04`) and code/data only.

## Verification Floor

- Contrast ≥ 4.5:1 for body and button text, ≥ 3:1 for large text.
- All browser surfaces themed (`::selection`, `scrollbar-color`, `caret-color`, `:focus-visible`, `text-underline-offset`).
- No `impeccable detect` findings at `1440×900` or `390×844`.
