# Antigravity handoff: remaining Synovate validation

## Read current state first

The prototype cleanup has been implemented. Start with:

1. `docs/PROTOTYPE_ARCHITECTURE.md` for the intended workflow and behavior.
2. `docs/CLEANUP_VALIDATION.md` for what was actually validated and its limits.
3. `docs/CLEANUP_HANDOFF.md` (read its **Current state** section; older chronology is historical).
4. `CHAT_HANDOFF.md` only if more repository context is needed.

These are handoff notes, not proof that the current working tree still matches every claim. Inspect the current code, test commands, scripts, fixtures and saved run records before drawing conclusions. Do not trust stale TODOs or historical diagnoses without checking whether they were fixed later.

## Working rule

Do not edit code based on an assumption, an old note, a benchmark label, or a model's unsupported output. First trace the relevant current path from workflow through provider/storage/reporting code, identify the applicable contract and tests, and reproduce the suspected defect with the smallest safe diagnostic. Verify the observed result in logs, persisted records or artifacts. If there is a real defect, make the smallest targeted correction, add a regression test for the behavior, run the relevant checks, and inspect the diff for collateral changes. Explain any conclusion that remains uncertain.

Preserve the existing dirty working tree and all user data. Do not reset, clean, overwrite `.env`, print credentials, clear usage history, mutate the main application database for experiments, commit or push. Use the repository's isolated validation scripts/directories and public allowlisted fixtures. Keep expected labels outside production model inputs. Do not start a persistent server/worker or use the browser/UI; UI acceptance belongs to the user. Be mindful of the user's limited weekly model budget: favor offline checks and short, isolated live runs; state expected calls/cost/limits before optional broad repetitions, and don't run redundant trials.

## Four validation items remaining

### 1. Re-run development cases 02 and 03 on current code

The earlier matching labels predate the final comparison-proof, verifier-schema and output-budget fixes. Run the cases through the normal full workflow from fresh isolated storage, using current scripts and source. Check run records to confirm current code/prompt versions were used and that expected labels/reviewer notes never entered provider input. Report execution completion, assessment completeness, verdict, source coverage, unresolved material comparisons and recorded usage separately. Preserve any interrupted/failed runs and their usage; do not turn a provider failure into an academic verdict or alter logic to fit the expected label.

### 2. Measure fresh-discovery repeat consistency

Run a small number of genuinely fresh evaluations for the same synopsis (start with one case, then decide whether another is useful). Do not use frozen reassessment or saved-research replay for this: those hold discovery constant. Compare retrieved works/versions, acquisition status, page coverage, verified relationships, material unresolved items and final assessment. A differing result is a signal to investigate the exact evidence or stage that changed, not by itself proof of a bug. Distinguish retrieval variance from judgment variance and do not claim general reliability from a small sample.

### 3. Validate failure and uncertainty paths end to end

Use focused existing tests or isolated fault-injection fixtures to check provider outage/fallback, malformed or truncated structured output, unavailable/changed papers, and material comparisons that remain unresolved. Follow each case through persisted status and user-facing result: it should either recover within the documented bounded retry policy or stop with a clear operational/incomplete explanation. Verify failed attempts and actual/uncertain usage are retained, queue ownership is released when appropriate, and unknown evidence cannot silently support novelty or an academic verdict. Avoid real paid failures if a deterministic mocked/provider-contract test proves the behavior; only use a live call where it resolves a specific remaining uncertainty.

### 4. Complete report and export audit

Inspect current `reporting.py`, report schemas and `scripts/verify_all_results.py` before relying on previous audit claims. On completed and incomplete/interrupted isolated examples, verify JSON, DOCX and PDF exports against the saved immutable result: citations point to owned evidence, quotations/locations match their source records, unresolved coverage and operational limits are visible, and incomplete work is not presented as a completed verdict. Exercise local download paths and report rebuild from the saved rubric/version without network/model calls or changes to the historical judgment. Keep generated artifacts and verification output in the isolated validation directory.

## Done means

For each item, record the exact command/run IDs, code revision or operation/schema versions, evidence inspected, outcome, limitations and any remaining issue in `docs/CLEANUP_VALIDATION.md` or a clearly linked follow-up note. If a defect is found, fix only after reproducing it, add a focused regression check, run applicable offline checks, and re-audit the diff. Do not declare the prototype generally accurate or deterministic based only on these development cases.

The existing report records 170 passing tests plus lint/syntax/fixture checks; current-code saved-research and frozen trials both returned Acceptable with 15 verified relationships; and a DeepSeek image-fallback scan diagnostic grounded nine transcriptions and one diagram relation. These are bounded prior results, not substitutes for the four items above. The user may have limited weekly model usage, so coordinate any expensive optional reruns with them and prioritize the smallest informative validation.
