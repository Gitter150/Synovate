# Product

<!-- impeccable:product-schema 1 -->

## Platform

web

## Users

- **Undergraduate CS/AI students:** Pre-checking 1–3 page project synopses before submission to catch methodological, feasibility, or evaluation gaps and see related prior work.
- **Faculty, advisors, and project reviewers:** Evaluating student proposals with traceable evidence, rubric-based defect verification, and downloadable DOCX/PDF review reports.

## Product Purpose

Synovate evaluates 1–3 page undergraduate CSE project synopses against published literature and open-source repositories. It separates problem clarity, prior-art contribution, technical soundness, feasibility, and evaluation design; verifies defect anchors and prior-art comparisons against primary evidence; and produces structured reports and actionable repair guidance.

## Positioning

Unlike generic AI graders or black-box checkers, Synovate separates educational merit, engineering integration, and scientific originality; requires two-sided quoted or confirmed visual proof for prior-art comparisons; and explicitly surfaces unavailable PDFs, unconfirmed visual observations, operational interruptions, and unresolved comparisons rather than fabricating certainty.

## Operating Context

- Delivered as a local/self-hosted web workspace (`http://127.0.0.1:8765`, FastAPI API + vanilla ES-module frontend) paired with a background SQLite/LangGraph worker and CLI (`synovate worker`, `serve`, `submit`, `queue`, `status`, `reassess`, `doctor`).
- Nine visible evaluation stages (`Intake → Search plan → Literature discovery → Inspect sources → Compare contributions → Counter-evidence check → Rubric assessment → Verify evidence → Build report`), plus a zero-call offline demo mode and downloadable `.docx` / `.pdf` / `.json` reports.
- **Planned evolution:** Scale from single-evaluation `queue_slot` execution into a concurrent multi-synopsis review tool (still lightweight local or self-hosted) while preserving per-run evidence isolation and shared API rate pacing.

## Capabilities and Constraints

- **Inputs:** PDF (1–3 pages), TXT, Markdown, and DOCX (DOCX upload conversion requires LibreOffice `soffice`), capped at 8 MB (`MAX_UPLOAD`). Report downloads (`.docx`, `.pdf`) use built-in local renderers.
- **Technical & security boundary:** Zero-build static frontend (`src/synovate/static/`), loopback FastAPI with strict `Content-Security-Policy` (`default-src 'self'`), `RequestGuard`, and `TrustedHostMiddleware`.
- **Reuse & reassessment:** Identical uploads reuse compatible complete evaluations unless **Run a fresh evaluation** is checked; frozen reassessments hold saved evidence fixed while rerunning assessment.
- **Provider resilience:** Direct Gemini native PDF reading with sticky OpenRouter DeepSeek page-image fallback; observational token/cost recording without artificial spending caps blocking valid work.
- **Undecided constraints:** Target accessibility conformance level (beyond existing semantic HTML, skip link, ARIA live alerts, and keyboard focus management) and multi-user authentication boundaries for self-hosted lab deployments remain open.

## Brand Commitments

- **Name & voice:** `Synovate` ("Synopsis review", "Local research workspace") — calm, scholarly, transparent, and non-alarmist about uncertainty.
- **Confirmed assets:** Logo mark (`src/synovate/static/synovate-logo.png`), display font (`src/synovate/static/playball-regular.ttf`, license in `playball-license.txt`), forest-green workspace theme (`#f5f6f0` / `#215647`), and structured rubric definitions (`src/synovate/rubric.json`).

## Evidence on Hand

- Current runtime contract and validation records: `docs/PROTOTYPE_ARCHITECTURE.md`, `docs/CLEANUP_VALIDATION.md`, `IMPLEMENTATION_STATUS.md`.
- Public fictional development benchmarks: `benchmarks/inputs/synopsis-01.pdf`, `synopsis-02.pdf`, `synopsis-03.pdf`, synthetic scan fixture `benchmarks/validation/unseen-01.pdf`, and scripted demo text (`DEMO_TEXT` in `src/synovate/demo.py`).
- No customer testimonials, institution logos, external adoption numbers, or pricing tiers exist; future surfaces must not fabricate them.

## Product Principles

1. **Honesty over false certainty:** Always show unavailable sources, unconfirmed observations, operational limits, and unresolved comparisons explicitly.
2. **Evidence-owned findings:** Ground every rubric defect, repair suggestion, and prior-art overlap in verified synopsis passages/visuals and inspected external sources.
3. **Separate distinct axes:** Keep educational value, engineering integration, scientific originality, execution status, and usage telemetry clearly separated.
4. **Actionable repairability:** Surface concrete minimum repairs anchored to stated proposal commitments so students can fix real defects before submission.
5. **Reliable multi-synopsis throughput:** Support concurrent evaluations safely without breaking queue fairness, provider pacing, or per-run audit integrity.
