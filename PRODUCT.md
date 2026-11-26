# Synovate — Product Truth

## What it is

Synovate is a local-first academic synopsis evaluator for undergraduate CSE students and
faculty guides. Users upload a 1–3 page project synopsis (PDF, DOCX, TXT) and receive a
full structured academic evaluation: related-work discovery with claim-level comparisons
traced to open research databases, rubric assessment across academic criteria, feasibility
analysis, novelty recommendations, and downloadable Word + PDF reports.

## Mechanism

Upload a synopsis → background worker searches open research databases, samples claims,
runs rubric criteria, synthesises novelty gaps → structured report with traceable citations.
One evaluation runs at a time; the worker persists independently of the browser tab.

## Audience

**Primary:** Undergraduate CSE students submitting project synopses for academic review
(first-time academic writers; need clarity over jargon; want to know their gaps before
submission).

**Secondary:** Faculty guides and project coordinators reviewing student proposals
(need a structured, citation-grounded audit trail; value report downloads for record-keeping).

## Scene

Laptop in a university workspace, ambient daylight or low evening light. The tool is opened
once per synopsis cycle — deliberate, task-focused, not casual browsing.

## Positioning

- **Local-first**: No synopsis data leaves the machine. All processing is performed by a
  local worker daemon. No cloud dependency on user data.
- **Evidence-traceable**: Every claim comparison and rubric finding links back to a specific
  passage in a source document. Not black-box AI — a verifiable audit trail.
- **Academic register**: Output reads like a faculty review, not a marketing summary.
  Verdict language matches academic standards (Acceptable / Needs revision / Major redesign).

## Constraints

- Python/FastAPI backend served at `http://127.0.0.1:8765`.
- Plain ES module frontend — no framework, no bundler.
- Two-page SPA: Landing (`/`) + Extractor (`/extract`). Sand-particle canvas transition is
  a core design identity element (retained).
- File formats: PDF, DOCX, TXT, Markdown — up to 8 MB.
- 170 pytest suite must remain green. No changes to Python files.

## Brand commitments

- The cinematic sand-particle disintegration transition from landing to extractor is a
  durable brand identity element. It is preserved in all redesigns.
- The name "Synovate" is set in a display typeface on the landing hero — not a system font.
- Local-first and evidence-traceable are the two values that may never be obscured or
  de-emphasised in copy.
