# Synovate Workflow — Verified Audit of Pitfalls & Redesign Direction

> **Scope:** `src/synovate/` — verified against the actual codebase.
> **Status:** Audit-only. No code has been changed. Implementation planning follows separately.
> **Severity legend:** 🔴 Critical · 🟠 High · 🟡 Medium · 🔵 Design Choice / Hypothesis

---

## Table of Contents

1. [Root Cause of the Narrow Inspection Funnel](#1-root-cause-of-the-narrow-inspection-funnel)
2. [Search & Discovery Flaws](#2-search--discovery-flaws)
3. [Parallelization Gaps](#3-parallelization-gaps)
4. [Transparency & Logging Gaps](#4-transparency--logging-gaps)
5. [Prompting & Model Configuration](#5-prompting--model-configuration)
6. [Intentional Design Bounds & Hypotheses (Not Bugs)](#6-intentional-design-bounds--hypotheses-not-bugs)
7. [Architecture & Implementation Direction](#7-architecture--implementation-direction)

---

## 1. Root Cause of the Narrow Inspection Funnel

This is the primary mismatch between the user's goal (broad prior-art comparison) and the current workflow. It is a **variable funnel** shaped by three compounding choke points:

### 1.1 `fuse()` retains at most 15 works (`limit=15`) (🔴 Critical)
**File:** `src/synovate/workflow.py:288` → `src/synovate/research.py` (`fuse(..., limit=15)`)
```python
works, found = fuse(attempts, self.run)  # defaults to limit=15
```
Even when discovery returns 40–70+ unique works across platforms, `fuse()` discards everything past the top 15 before screening even begins.

### 1.2 LLM shortlist is capped at 4 papers + 2 repos (🔴 Critical)
**File:** `src/synovate/workflow.py:304-340`
- `evidence_packet(..., max_records=4)` (and `max_records=2` for repos) seeds only the **deterministic fallback** when LLM screening is unavailable or in demo mode.
- The LLM screening call (`model:screen:v2:{index}`) *does* receive the full retained `works` list (up to 15), **not** just 4.
- However, the screening prompt instructs `"Select up to four papers and up to two repositories"`, and `acquire()` hard-slices the result to `[:4]` papers and `[:2]` repos (`workflow.py:335-338`). The model can also choose fewer than 4.
- Works outside that shortlist generally get `comparison_selected = False` and are never compared — even by abstract (exception: in `acquire()`, a repository that already has a `readme` gets `comparison_selected = True` even if not on the LLM shortlist, `workflow.py:364`).

### 1.3 No deep-reading backfill when shortlisted papers have no readable PDF (🔴 Critical)
**File:** `src/synovate/workflow.py:362-376` → `src/synovate/reader.py:150-182, 439-446` (`read_paper`, `work_evidence`)
A shortlisted paper with no readable PDF **can still be compared using its abstract** (`work_evidence()` emits `abstract_only` evidence and the work remains `comparison_selected = True`). However, it cannot receive full-text page reading, and the workflow **never promotes another candidate** from the retained pool to use the unused deep-reading slot.

**Illustrative funnel example:**
`40–74 found → ≤15 retained by fuse() → ≤4 shortlisted → (e.g.) 1–2 with open PDF → 1–2 deeply read`

---

## 2. Search & Discovery Flaws

### 2.1 arXiv query syntax is brittle and over-restricted (🔴 Critical)
**File:** `src/synovate/planning.py:59-60` → `src/synovate/research.py` (arXiv search)
- `normalize_query()` keeps only the first 5 keywords for `arxiv`.
- `research.py` builds `" AND ".join(f'all:"{word}"' for word in clean.split()[:5])` — 5 exact quoted words ANDed together.
- Minor phrasing differences (e.g., `"calibrated"` vs `"calibration"`) cause arXiv to return 0 hits.

### 2.2 Semantic Scholar can receive 0 queries (🟠 High)
**File:** `src/synovate/planning.py:6, 21-22` → `src/synovate/workflow.py:214`
- `MAX_DISCOVERY_QUERIES = 7`, with up to 2 slots reserved for `citations[:2]`, leaving 5–7 slots for all platforms.
- Note: `FAMILY` in `planning.py:21-22` groups `"semantic"` (OpenAlex semantic search) with `"openalex"` (`"openalex"` family), while `"scholar"` (Semantic Scholar) is its **own** family.
- However, the planning prompt only requires `"GitHub and at least two available paper platforms"`. If the model chooses OpenAlex + arXiv + GitHub (or Crossref), Semantic Scholar (`scholar`) can still get **0 queries**.

### 2.3 Only `seeds[0]` is used for Semantic Scholar recommendations, with `limit=5` (🟠 High)
**File:** `src/synovate/workflow.py:257-259` → `src/synovate/research.py` (`related`)
```python
seeds = [work["scholar"] for attempt in records for work in attempt["works"] if work["scholar"]]
if seeds:
    records.append(self.research.search(self.run, "related", seeds[0]))
```
Only the first Semantic Scholar ID in the results is expanded, and the recommendation request asks for `limit=5` even though the Semantic Scholar Recommendations API supports up to 500.

### 2.4 `PAGE_SIZE = 10` globally (🟡 Medium)
**File:** `src/synovate/research.py`
All search connectors default to 10 results per query, even though OpenAlex, Semantic Scholar, and arXiv support larger page sizes in a single request. (Raising this alone won't help unless `fuse()` and screening limits are also raised.)

### 2.5 Crossref search only uses `query.bibliographic` (🟡 Medium)
**File:** `src/synovate/research.py`
Crossref queries only `query.bibliographic`, without using Crossref's other field-specific query parameters.

### 2.6 OpenAlex PDF URL extraction misses secondary OA fields (🟡 Medium)
**File:** `src/synovate/research.py` (`normalize("openalex")`)
Only checks `best_oa_location.pdf_url` and `content_urls.pdf`, ignoring `primary_location.pdf_url`, `open_access.oa_url`, and `locations[*].pdf_url`.

### 2.7 Repository file inspection is narrow (🟡 Medium)
**File:** `src/synovate/research.py`
Repo inspection reads only `docs[:1] + source[:1]` (max 2 files, `[:2200]` chars each) and truncates READMEs to `lines[:120]` / `[:9500]` chars. (Note: limiting `REPO_LINK` in `workflow.py:195` to public `github.com` repositories is a stated project scope boundary, not a bug.)

### 2.8 Counter stage capped to 5 new works (🟡 Medium)
**File:** `src/synovate/workflow.py:624`
`new_works = sorted(unseen, key=lambda work: work["id"] not in preferred)[:5]` — counter-search is capped at 5 unseen works across all candidates.

---

## 3. Parallelization Gaps

### 3.1 Discovery queries run sequentially (🔴 Critical)
**File:** `src/synovate/workflow.py:255`
```python
records = [self.research.search(self.run, item["source"], item["terms"]) for item in queries]
```
All search API calls execute one after another instead of running concurrently across platforms.

### 3.2 Counter-stage queries run sequentially per candidate (🟠 High)
**File:** `src/synovate/workflow.py:607-611`
```python
primary = [
    self.research.search(self.run, query["source"], query["terms"], f"counter:{cid}")
    for query in candidate["queries"]
]
```
Each candidate's counter-queries execute serially in a nested loop.

---

## 4. Transparency & Logging Gaps

### 4.1 Funnel counts are conflated, and UI `"Sources inspected"` can undercount (🔴 Critical)
**File:** `src/synovate/api.py:78-83, 154`
- `"Found"`, `"Retained (fuse)"`, `"Screened / Selected"`, `"PDF Available"`, and `"Pages Actually Read"` are distinct counts. The UI currently surfaces `"Records found"` and `"Sources inspected"` without clearly separating why the rest dropped out.
- In addition, `api.py:82-83` computes `sources_inspected` by counting works with `work.get("readme") or work.get("reading", {}).get("observations")`, rather than checking whether PDF pages were `oriented` or whether repository `files` were inspected. Any paper whose PDF pages were read but yielded zero `observations` is excluded from `"Sources inspected"`, contributing directly to the "only 1–2 inspected" impression. (In `acquire()`, `inspect_repository()` currently only runs when `readme` is truthy, `workflow.py:358`, but the counter itself is still an unreliable proxy for pages or files inspected.)

### 4.2 Screening rationale (`screening:0/1`) is saved but hidden (🟠 High)
**File:** `src/synovate/workflow.py:339`
The LLM's shortlist explanations (`screening:{index}`) are stored in SQLite `operations` but are not surfaced in the Progress page or Report UI.

### 4.3 `alternative_failures` are not rendered in the UI or DOCX (🟡 Medium)
**File:** `src/synovate/reader.py:164-168`, `src/synovate/static/views.js:751`, `src/synovate/reporting.py:167`
The report and UI *do* show `work.reading.unread_reason` and `supplement.unread_reason`, and `alternative_failures` is preserved in the raw JSON report (via the reading manifest). However, `alternative_failures` (which hosts were tried and why each failed) and `fuse()` ranking/deduplication rationale are not rendered in the UI or DOCX report.

### 4.4 Live per-platform search breakdown is not shown during discovery (🟡 Medium)
`searches` appear in the final report, but during the `discover` stage the Progress page does not show per-platform queries, latencies, hit counts, or errors live.

### 4.5 Generic worker failure message hides root cause in UI (🟡 Medium)
**File:** `src/synovate/workflow.py:1198-1202`
Unexpected exceptions (such as LangGraph `GraphRecursionError` if `recursion_limit=28` is ever hit, or local runtime errors) log locally via `LOG.exception(...)` but surface only `"A local workflow step failed. Check the worker diagnostic and resume."` to the user.

---

## 5. Prompting & Model Configuration

### 5.1 Planning prompt vs. code limit mismatch & platform ambiguity (🟠 High)
**File:** `src/synovate/workflow.py:212-218`, `src/synovate/planning.py:6`
- Prompt says `"Use at most eight queries"`, while `MAX_DISCOVERY_QUERIES = 7`.
- Saying `"Choose GitHub and at least two available paper platforms"` allows the planner to omit Semantic Scholar entirely even when `SEMANTIC_SCHOLAR_API_KEY` is configured.

### 5.2 Screening prompt gives no open-access / readability preference (🟠 High)
**File:** `src/synovate/workflow.py:319-325`
The screening prompt caps selection at 4 papers without preferring accessible open-PDF candidates or flagging backup candidates when full text is unavailable.

### 5.3 Comparison prompt repeated verbatim per paper per batch (🟡 Medium)
**File:** `src/synovate/workflow.py:405-430`
A ~1,500-character instruction string is sent repeatedly inside every `compare_work()` batch call.

*(Note: `SYSTEM` in `models.py:32` specifies `"undergraduate CSE synopses"`, which matches `PRODUCT.md` and is intentional.)*

---

## 6. Intentional Design Bounds & Hypotheses (Not Bugs)

The following items are **real constraints in the code**, but they are deliberate product/operational bounds or unverified hypotheses rather than clear defects:

- **3-page synopsis limit (`MAX_PAGES = 3`, `MAX_TEXT = 32_000`)** (`config.py`, `intake.py:35,125`): Explicit product scope in `PRODUCT.md`.
- **`max_workers=3`** (`acquire`, `compare`, `reader.py`): Controlled per-evaluation concurrency to stay within provider rate limits and local resource bounds.
- **Single-worker serial queue (`worker()`, `workflow.py:1147`)**: Current prototype constraint, **not** the target state — `PRODUCT.md` explicitly requires scaling to concurrent multi-synopsis throughput while preserving per-run isolation and shared rate pacing.
- **3-attempt gateway bound (`ATTEMPTS = 3`, `gateway.py:13`) & 4s Gemini spacing (`models.py:401`)**: Intentional retry and rate-limit protection.
- **1 refinement round (`after_comparison`, `index >= 1`) & `recursion_limit=28` (`workflow.py:1168`)**: Bounded iteration budget.
- **Fresh evaluation on re-upload**: Already supported via `#fresh` (`"Run a fresh evaluation"`) in `index.html:59`, `app.js:95-97`, and `api.py:260`.
- **Search timeouts & SQLite durability**: `transport.py:12,34,59` *does* enforce timeouts (`TIMEOUT = 22`s, `httpx.Timeout(8, connect=5)`), and `evaluate()` uses `SqliteSaver(db)` with `durability="sync"`, which persists synchronously to `checkpoints.sqlite`.
- **Model quality hypotheses**: `thinkingLevel: "minimal"` (`models.py:330`) and `reasoning: {"enabled": False}` on planning (`models.py:508-509`) are configuration choices; whether they measurably degrade intake/planning quality on novel synopses is a hypothesis to benchmark, not a proven defect from reading the code alone.

---

## 7. Architecture & Implementation Direction

> Updated direction after critically reviewing earlier brainstorms.

### What NOT to do
- **Do not** send 1 separate LLM request per abstract across 70 papers and treat it as free — that adds 70 paid/rate-limited calls.
- **Do not** rely on fragile PDF text-layer regexes (section headings / figure captions break on multi-column, scanned, or custom-font PDFs).
- **Do not** read *only* introductions and conclusions for final novelty decisions — methodology and implementation details in middle pages often decide whether a paper actually overlaps.

### Recommended Redesign: Broader Funnel + Parallel Platform Lanes + Backfill

1. **Parallel Platform Lanes in `discover()`**
   - Execute independent search connectors concurrently (`ThreadPoolExecutor`) rather than sequentially.
   - Guarantee coverage across configured platforms (OpenAlex keyword + semantic, Semantic Scholar, arXiv, Crossref, GitHub) — which requires raising `MAX_DISCOVERY_QUERIES` (currently `7`, which cannot fit 6 source types + up to 2 citation queries) or separating citation lookups from the discovery query budget.
   - Fix arXiv's overly restrictive 5-word exact-AND query syntax, expand Semantic Scholar recommendations beyond `seeds[0]` / `limit=5`, and check OpenAlex `primary_location.pdf_url` / `open_access.oa_url`. (Whether additional Crossref query fields improve topic-focused searches should be tested.)

2. **Expand Retained Pool & Batched Abstract Screening**
   - Raise `fuse()`'s retained pool above 15 (e.g., starting around 30–50 as an initial target to benchmark and tune).
   - Run **batched** abstract/metadata screening across the retained pool (grouping works into bounded batches rather than 1 call per paper) so strong candidates aren't silently dropped before screening, while preserving `"unknown"` whenever abstract evidence is insufficient.

3. **Larger Bounded Shortlist + Automatic Open-PDF Backfill**
   - Because `assessment.py:42-43` forbids establishing `supported_difference` from `abstract_only` evidence (only `full_text`, `code_inspected`, or `visual_observation` qualify), abstract screening alone can flag overlaps and rank candidates, **not** prove novelty. Deep reading with backfill is therefore essential.
   - Increase the deep-reading shortlist beyond 4 papers (bounded to respect rate limits and latency).
   - When a shortlisted paper has no accessible open PDF, record its `unread_reason` + `alternative_failures`, keep it at abstract-level comparison if useful, and **automatically promote the next-ranked readable candidate** into the deep-reading slot.
   - Keep concurrency controlled (`ThreadPoolExecutor` sized for provider limits) and preserve existing citation/grounding invariants.

4. **Full Funnel Ledger in Progress UI & Report**
   - Expose distinct counts and per-work status across the full funnel:
     **Discovered (per platform) → Retained (`fuse`) → Screened (with `screening:0/1` rationale) → PDF Attempted (`alternative_failures` / `unread_reason`) → Pages Inspected → Compared**.
