# Cleanup handoff - implementation delivered, 25 November 2026

## Current state (supersedes historical notes below)

The cleanup is implemented. See `PROTOTYPE_ARCHITECTURE.md` for the runtime contract and `CLEANUP_VALIDATION.md` for validation evidence and limits. The remaining-proof and verifier-envelope issues described below have been corrected and exercised live: trial `679e39bc626c4ec3a98525b8a5133d01` and frozen repeat `b61780fd303445d09f17da70eb94b7c3` both completed Acceptable, preserving 15 semantically verified relationships and 39 honest unknowns. Both report/artifact integrity checks passed. The full offline suite passed 170 tests; final provider-contract regression passed after increasing the panel/challenge output allowance to accommodate measured hidden reasoning plus rubric JSON.

The user then reported less than 10% weekly limit and asked to hurry. Final cases 02/03 and broader fresh-discovery/repetition trials were deferred; do not claim these were run on the final implementation. Optional recommendation research was omitted only from the last shortened diagnostic, not from production. The final scan diagnostic tests image fallback and grounding only, without literature search or academic labeling. Its result is recorded in `CLEANUP_VALIDATION.md`.

No commit, push, browser/UI inspection or credential modification was performed. Preserve the pre-existing dirty working tree. Any future validation should use new isolated directories and preserve usage. The chronology and earlier task lists below are historical, not outstanding instructions to automatically restart benchmarks.

## Historical implementation chronology

## Resume instruction

The user has now explicitly asked to continue. Resume the COMPLETE assessment implementation; the pause described below is historical. The cleanup is **not finished** until final validation is complete. The missing-proof contract has been corrected with required nullable proof fields, a local non-unknown/proof validator and a precise bounded repair. The current operation is `model:compare:v5`. A public probe produced actual quoted proofs; wrong-claim quotations are rejected and the task now explicitly scopes them to the claim's own passage.

Further live validation exposed malformed verifier envelopes from a routed endpoint. Corrected the invalid empty inference enum for comparison-only batches, and include the structural output schema in the model's instructions as well as the API parameter. OpenRouter documents that enforcement varies by endpoint. A verifier/provider failure that blocks scientific contribution is now reported as operational, rather than a substantive academic conclusion. Latest public replay `71bc399a77b849eab4a8747f4b516fde` in `data/validation/proof-final-01` loaded before the last verifier corrections; its proof-bearing raw comparisons reached checking, but that old verifier request failed bounded repair and downgraded relationships. It is not final semantic-validation evidence. New final trials must load current source.

Last full suite after required proofs: 165 passed. Four missing-proof repair/accounting tests and a provider-failure classification parameter were added afterward; a newer full suite is running. Prototype/live-provider-contract checks passed after explicit schemas. `scripts/replay_research.py` now supports `--frozen-repeats 2` for a fresh saved-research trial followed by frozen judgment. Still run the scan probe, current-head semantic validation, cases 02/03 and frozen repeats; finalize status and limitations. No false claims of general accuracy.

Workspace: `C:\Users\Chinmay Panghri\Desktop\Synovate`, PowerShell, `.venv/Scripts/python.exe`. Python generally requires tool escalation because its actual executable is inaccessible in the sandbox. No subagents are authorized. Preserve the large pre-existing dirty working tree; no reset, commit or push. Never print or overwrite `.env`. Do not launch a browser, UI preview, headless browser or screenshot the UI; the user does UI acceptance. Include refreshed battery percentage at the end of responses.

## Implemented direction

The current contract is `docs/PROTOTYPE_ARCHITECTURE.md`. Root architecture/plan/guide documents have supersession notices. `IMPLEMENTATION_STATUS.md` has a cleanup entry at the top, but its final validation paragraph is still pending.

- Workflow 3, rubric 2; retain nine visible LangGraph stages and at most one discovery refinement.
- Removed spending ceilings, cumulative token admission, assessment reserves, speculative daily quotas, shared circuits, mandatory smoke gates, key-cap admission and provider price pins. Preserve usage, uncertain billing, resource bounds and three total attempts per logical operation including document fallback.
- Human Resume creates a journaled retry cycle without erasing usage. Restarts alone do not reset attempts. Queue waiting/failure/input-required outcomes release ownership. Timed retries compete normally. Credential cooldowns fingerprint values so replacing a key does not inherit its old cooldown; values are deduplicated.
- Gemini native PDF route falls back to configured OpenRouter DeepSeek with complete page images and text/maps. Successful fallback is sticky within an evaluation/retry cycle. Direct native request profile is 45 seconds. Routed profile is now **300 seconds**, after a real 150-second structured-response timeout. Comparison, extraction, screening and assertion checks disable hidden reasoning; panel and material challenge retain low reasoning.
- Read all pages of shortlisted papers, not sparse lexical windows. Up to eight pages in a batch, otherwise overlapping six-page units. Render full pages, including vector content, and crops for unresolved detail. Confirm scans/visual relations. Latest optimization sends only referenced pages to visual confirmation, rather than every page in the orientation batch.
- Preserve all material claims, full synopsis text chunks, source observations and qualifications. Removed silent truncation and locator clamping. Bounds fail explicitly. Evidence IDs include source version/image identity.
- Comparator sees complete evidence records and full synopsis context, can request up to two specific main-paper/supplement page locations with neighboring context, then one focused reread. New version guard refuses to mix targeted passages from a different PDF hash and preserves unresolved reading reasons.
- Comparison proof is checked in code, followed by a batched semantic support pass. This production path currently has the unresolved proof-output defect below.
- One five-criterion PanelAssessment, one MaterialChallenge for grounded concerns, one deterministic verdict mapping. Educational replication / engineering integration / scientific originality are separate. Unknown material scientific comparisons cannot certify a scientific contribution. Optional improvements alone do not require revision.
- Identical website uploads reuse a compatible complete result; explicit fresh checkbox requests a fresh evaluation. Completed reuse hashes executable policy while ignoring comments/formatting. Request aliases preserve idempotency. Frozen assessments hold evidence and checked comparisons fixed while rerunning judgment.
- Immutable JSON -> local DOCX/PDF; rebuild uses saved rubric. No model polishing. Usage uncertainty and real reading coverage are visible.

## Latest fixes after the previous session

1. Corrected comparison prompt: a shared feature does not require identical settings or a paper describing the proposal itself; omit unrelated constraints rather than generating an all-to-all matrix. Fallback material coverage uses methods when intake labels no claims as contributions.
2. Paper and repository selection now share one semantic screen: up to four papers / two repositories. Explicit empty selection is respected, excluded candidates stay shallow. `model:screen:v2:<round>` is the current operation name. Deterministic selection is fallback when screening fails.
3. Actual fresh run hit a paid timeout with hidden reasoning enabled for comparisons. Disabled it again and increased the routed request profile from 150 to 300 seconds. Initial comparisons now use `model:compare:v4:...` to avoid mixing old request bindings.
4. Actual refinement began re-reading already inspected papers solely because questions changed. Fixed `acquire`: reuse unchanged PDF reading across refinement; retain pinned repository commits. Compare PDF metadata identity before reuse. Fixed `compare`: retain prior relationships for unchanged evidence/coverage and compare only new/changed work. Tests verify unchanged sources incur no second reading/comparison and changed sources do.

## Critical next implementation task: comparison proof contract

Live raw comparisons now identify overlaps, but the model leaves `shared_feature` and `documented_contrast` null. They are optional fields with defaults in `domain.Comparison`. Code correctly downgrades unsupported relationships, so the output ends with **all comparisons unknown** and the batched semantic checker never runs. Do not interpret a matching academic label as proof the novelty comparison works.

Evidence from isolated run `fb5663a413894729be41b3aaee2ddb57`, round 1:

- `analysis:1`: 41 rows, 26 partial_overlap / 15 unknown.
- `checked_analysis:1`: 41 unknown.
- `comparison_findings:1`: 31 supported / 10 uncertain; here "supported" includes a correctly unknown relationship after missing proof, not a resolved overlap.
- Zero `model:check-comparisons:*` calls because no structurally proved resolved relationships survived.
- Example raw source NAB comparison says both provide a repeatable evaluation environment, with valid source IDs, but both proof objects are null.

Planned fix, **not implemented yet**: make nullable proof fields required in the routed output schema, strengthen the task/schema description, and locally reject non-unknown relationships lacking a two-sided proof. Add a precise repair error (e.g. comparison_proof). Ensure a legitimate shared feature can be emitted and pass quotation/ownership checks before the existing batched semantic check. Do not add another full per-paper model verifier. Update provider-shaped fixtures if required fields change. Validate with a small isolated public-evidence comparison first, then actual pipeline runs. Inspect resolved relationships and cited reasoning, not only verdict labels. Preserve unknown when the evidence is truly missing.

`apply_comparison_checks` deliberately has an internal feature-level `documented_contrast` result, distinct from whole-contribution `supported_difference`; UI and historical tests already support it. Do not accidentally "fix" this into a whole-design difference.

## Validation state and commands

Last whole-suite pass: **161 passed in 57.74 seconds**, before the latest version/refinement tests. After timeout-profile correction, prototype/live-contract/safety: **61 passed**. After version guards: prototype **29 passed**. New refinement tests initially failed because the test fixture omitted required `image_sha256`; fixture fixed, both refinement tests then passed. Latest expected whole-suite count is about **165**, but it has **not** been rerun at this exact source state. Ruff over `src tests scripts benchmarks`, JS syntax and public fixture checks passed before the last small edits. Run appropriate full checks again after the proof fix.

Useful checks:

```powershell
.venv/Scripts/python.exe -m pytest -q --tb=short
.venv/Scripts/python.exe -m ruff check src tests scripts benchmarks
node --check src/synovate/static/app.js
node --check src/synovate/static/views.js
.venv/Scripts/python.exe scripts/check_fixtures.py
```

All live diagnostics use new isolated `data/validation/...` storage. Main `data/app.sqlite` was not reset or modified by this cleanup's diagnostics. Never clear queues/attempts to obtain a passing run. No persistent application server/worker was launched.

Public fictional Synopsis 01/02/03 PDFs are allowlisted in `benchmarks/README.md` and hash checked. `benchmarks/validation/unseen-01.pdf` is explicitly documented as a synthetic raster scan; no embedded text. Its prose and diagram need joint interpretation. Expected labels/reviewer notes must remain outside production model inputs.

Scripts:

- `scripts/run_benchmarks.py`: new empty isolated directory, actual full runs, optional repeats/frozen; saves separate execution/completeness/verdict/reasons/comparisons/usage.
- `scripts/replay_research.py`: imports only hash-matched public input plus plan/search/source records, never old judgments; fresh intake/comparison/judgment in fixed research mode. Does not validate fresh discovery.
- `scripts/verify_all_results.py --data-dir ...`: strictly read-only artifact/evidence integrity checks.
- `data/validation/recover_fresh.py`: scratch helper resumes the specific full-run diagnostic through normal Store action/worker, then runs a frozen assessment if it completes. Do not blindly run it before reviewing the proof failure and current state.
- `data/validation/scan_probe.py`: prepared but **not run**. Public synthetic scan, native credentials omitted only in diagnostic memory to exercise DeepSeek image fallback. Runs intake/grounding/rubric/export with no discovery, explicit diagnostic provenance. It must not be described as a fresh full literature review.

## Isolated live records

| Directory | Result / purpose |
| --- | --- |
| cleanup-01 | Initial public intake failed after Gemini 503s and truncated fallback hidden reasoning. Fixed extraction reasoning. |
| cleanup-02 | Narrative contradictions exceeded short-label schema. Fixed Notes types. |
| cleanup-03 | Safely cancelled obsolete per-page reader diagnostic. |
| cleanup-04 | Public Synopsis 01 fresh intake/discovery/all-page acquisition completed; cancelled superseded comparison diagnostic. Source run `050021e4fdba483daaee0357f000fc07`. |
| final-01 | Research replay `490419fd7d92400e82b1c09f0f0916aa` completed Acceptable, but all 114 comparisons unknown under the older prompt. Artifact integrity passed. Not final quality/stability evidence. |
| final-02-03 | Synopsis 02 `883cce53529d44398c56a357d6b965e1` was interrupted overnight; later cancelled through normal action journal. No completed case 03 here. |
| final-fresh-01 | Run `fb5663a413894729be41b3aaee2ddb57`: genuine fresh intake/discovery/acquisition; 8/8 NAB pages, 11/11 Kim pages, 42/42 metric taxonomy pages, one unavailable PDF explicitly recorded; relevant repositories inspected. First compare timed out at 150 sec. Resume exposed redundant refinement acquisition, stopped at boundary, fixed. Second Resume reached assessment with saved source evidence intact, but proof failure above remains. **Paused at user request during assess.** |

`final-fresh-01/results-before-resume.json` preserves the initial timeout outcome. The usage/attempt journal retains all failures and uncertain billing. Scratch recovery helper may update `results.json` with the user-requested pause outcome. Inspect database state, do not infer it from an old console session.

Historical saved public research for later case diagnostics: Synopsis 02 source run `c7eac76c6aa14274861d2242190088e9`, Synopsis 03 `4a61f6b40ddb4926ae1c52c55efcc84a` in main storage. Research packet allowlist/hash check succeeded; no prior verdict is imported. Keep one live evaluation at a time.

## Pause mechanics / resumption safety

At pause, only assistant helper `data/validation/recover_fresh.py` was active, PIDs 15116/13580 (venv launcher and interpreter). Its isolated evaluation was changed to failed with a user-pause reason so the next normal boundary stops further work. In-flight requests may finish or remain uncertain; preserve their billing records. Process inventory must be rechecked before any future launch. Old terminal session IDs may no longer exist across turns.

Pause verified: the helper exited normally at a safe boundary; no assistant diagnostic/test process remained. The in-flight `model:assessment:v1:retry:2` response settled and is preserved. Evaluation status is failed at assess with `Evaluation stopped at a safe boundary.` This is the deliberate user pause, not a new code failure. Battery was 70% at final verification.

Because the saved checked comparisons and panel still reflect the unresolved proof-output defect, validate its eventual correction in a new isolated research replay, rather than reusing this cached panel as evidence of corrected behavior. The existing run and its checkpoint remain intact for investigation. Do not resume provider work automatically on this pause turn.
