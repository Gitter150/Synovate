# Synovate chat handoff

> **Current state: prototype cleanup implemented, 25 November 2026.** Read [docs/CLEANUP_VALIDATION.md](docs/CLEANUP_VALIDATION.md) and [docs/CLEANUP_HANDOFF.md](docs/CLEANUP_HANDOFF.md) first. They record the implementation, passing checks and live-validation limits. Broader benchmark reruns were deferred at the user's request to conserve their weekly limit. The older handoff below is historical context.

Prepared on 24 November 2026 in `C:\Users\Chinmay Panghri\Desktop\Synovate`.

## Current request and continuation

The user requested this Markdown handoff after new work appeared in `CHANGES.md`. This handoff incorporates the conversation and a fresh inspection of the current code, configuration flags and database. No implementation changes or live model calls were made while preparing it. The newest work was performed outside the earlier stage-audit sequence. Read `CHANGES.md` before relying on earlier statements in this conversation.

The user asked for nine separate audits of the nine visible processing stages. Stages 1 through 8 have been audited, with fixes, targeted failure tests, historical replays and selected live diagnostics. Stage 9, Prepare local reports, has not yet received its dedicated audit. The user may request that next. The latest request only authorizes the handoff deliverable.

## Product and user constraints

- Synovate evaluates student synopses. It searches research platforms and public GitHub repositories and produces a justified, cited verdict, academic improvement suggestions and novelty recommendations. The anomaly-detection proposals in the development dataset are inputs, never projects to implement.
- The product uses manual upload, a durable LangGraph workflow, real progress, one evaluation at a time, evidence-backed results and local Word/PDF downloads. Google Drive integration is deferred.
- No browser opening, previews, rendered-interface inspection, UI screenshots, browser installation or headless browser tests. The user tests the UI. Terminal API requests and offline tests are permitted.
- Keep the existing forest-green UI, supplied logo and cursive main headings. The user explicitly requested removal of decorative polygons. No current UI redesign is requested.
- Credentials are in `.env`. Never print their values, copy them into handoffs/frontend/reports, commit them, or overwrite `.env`. Recent `CHANGES.md` says another change added flags to `.env`; that historical statement does not authorize overwriting credentials now.
- The user confirmed Gemini free-tier credentials and explicitly directed removal of internal dollar caps. Effective configuration currently has spending enforcement disabled, Gemini free confirmation enabled, and paid fallback enabled. Request, workflow, concurrency and retry bounds still exist. Do not reinstate the obsolete $2 local pilot cutoff without instruction.
- Necessary bounded live diagnostics are authorized. Prefer the normal website workflow through terminal scripts. The user strongly objects to stopping after a plan, case-specific verdict patches, silent evidence loss and explanations unsupported by logs.
- Never feed answer keys or expected verdicts to production model inputs. Expected labels belong in external evaluation scripts only. Preserve original dataset sources.
- Include laptop battery percentage at the end of responses until told to stop. Last measured during this handoff was 79%. Refresh with `(Get-CimInstance Win32_Battery).EstimatedChargeRemaining`.
- Start background processes only when needed. The user has repeatedly asked to stop the worker or all assistant-started processes. Use hidden windows for authorized background launches. No Synovate serve/worker processes matched the terminal inventory during this handoff.

## Read these files

1. `TECHNICAL_PLAN.md`, `ARCHITECTURE.md`, `IMPLEMENTATION_GUIDE.md` and applicable `AGENTS.md` files. A root file search during this handoff returned no `AGENTS.md`.
2. `CHANGES.md` for the newest modifications, Knotify investigation and claimed benchmark verification.
3. `IMPLEMENTATION_STATUS.md` for implementation history and the eight stage audits. Earlier sections describe policies since superseded by newer entries.
4. `docs/RELIABILITY_REVIEW.md` for the stabilization design and paid-test authorization.
5. `synovate-analysis.md`, `benchmarks_summary.json`, `benchmarks_run.log`, `scripts/run_benchmarks.py` and `scripts/verify_all_results.py` for newer benchmark evidence. Some document links use `file://` and are inconvenient in chat. Prefer absolute Markdown file links.

## Repository and persistence

The GitHub repository is `Gitter150/Synovate`. Last inspected commit was `20a6063` (Show demo workflow as a GitHub-compatible image). The working tree has substantial tracked modifications and untracked code/tests/reports from multiple work periods. Do not reset, discard or assume these were committed. This handoff does not push anything.

Python environment is `.venv`; commands use `.venv/Scripts/python.exe` and `.venv/Scripts/synovate.exe`. `data/app.sqlite` holds evaluations, queue slot, operations, provider attempts, diagnostics and cooldowns. `data/checkpoints.sqlite` holds LangGraph checkpoints. Reports are under `data/evaluations/<run>/report/v1/`. Use read-only SQLite connections for investigation where possible. Never reset the usage ledger to obtain a passing run.

Useful commands from the project root follow.

```powershell
.venv/Scripts/python.exe -m pytest -q
.venv/Scripts/python.exe -m ruff check src tests
node --check src/synovate/static/views.js
.venv/Scripts/synovate.exe doctor
.venv/Scripts/synovate.exe queue
.venv/Scripts/synovate.exe status <evaluation-id>
.venv/Scripts/synovate.exe serve
.venv/Scripts/synovate.exe worker
```

The server defaults to `http://127.0.0.1:8765`. Server and worker are separate processes. A queued upload needs a worker. `synovate reassess <id>` uses frozen saved evidence and therefore does not test fresh intake/discovery. Distinguish it from a full upload run.

## Pipeline and code map

`workflow.py` connects `intake → plan → discover → acquire → compare → counter → assess → verify → report`. There is a bounded optional discovery/comparison refinement round.

| Component | Files |
| --- | --- |
| Intake and native-document grounding | `intake.py`, `domain.py`, `models.py` |
| Planning and source discovery | `planning.py`, `research.py`, `evidence.py` |
| Paper and repository inspection | `reader.py`, `research.py` |
| Comparison, concern resolution and verdict | `assessment.py`, `domain.py`, `workflow.py` |
| API, UI and report exports | `api.py`, `static/views.js`, `guidance.py`, `reporting.py` |
| Durable queue, metering and retry | `storage.py`, `gateway.py`, `transport.py`, `config.py` |

Stages 1–6 fixes included locator/quotation checks, evidence-status handoff, complementary searches, diagram search leads, connector recovery, canonical work fusion, version-sensitive reading, source access levels, candidate grounding and per-candidate counter-search coverage. Stage 7 now requests five named preliminary criteria without an overall verdict. Only quoted adverse observations open provisional concerns. Stage 8 independently verifies all criteria and derives the verdict in code. It resolves stable concern IDs as confirmed, dismissed or unresolved, preserves original evidence, and prevents a verified minor repair from hiding a potentially more serious unresolved defect. Operational interruption and substantive uncertainty have separate report fields.

Historical issues included malformed structured output, truncated reasoning, invented or dropped citations, contradictory assessment fields, proposal-readiness being confused with completed research, repair-scope misclassification, source/version reuse, empty novelty suggestions, repeated queue blocking and excessive/shared Gemini cooldowns. These require general evidence and contract fixes, never rules keyed to case names.

## New changes inspected in current code

- `models.py` now has paid `direct_openrouter()` fallback using `google/gemini-3.5-flash-lite`. Direct Gemini is configured as `gemini-3.5-flash-lite`; DeepSeek reasoning is `deepseek/deepseek-v4.1-flash-1017`. The reasoning route historically pins the configured OpenRouter provider. The Gemini fallback request has different routing controls and sends the PDF as native multimodal content.
- The fallback uses a separate `<operation>:openrouter` operation and saves a successful result under the original operation too. Its response format uses `strict: false`, followed by Pydantic validation. Inspect the gateway before repeating the documentation's claim that it is exactly one API attempt.
- PDF fallback token reservation now uses `12_000 + len(prompt_text.encode()) + maximum` instead of treating binary PDF bytes as text. This is a heuristic, not a measured universally accurate multimodal token count.
- `gateway.py` excludes failed attempts from both the COUNT and SUM in its model-budget aggregate and sets failed token estimates to zero unless actual usage/uncertain billing is retained. Review whether excluding failed attempts from COUNT weakens the intended total-attempt limit. Do not erase real provider-reported usage.
- Queue `finish()`/`claim()` and worker startup now release terminal stale owners. This supersedes earlier behavior requiring manual defer to release failed/needs-input runs.
- Workflow resume now compares only semantic fields `version`, `gemini`, `router`, `provider`, `rubric` instead of the complete workflow hash. Per-request binding still exists. Review compatibility before assuming arbitrary resumed state is safe across schema, policy or evidence-selection changes.
- `domain.py` now truncates labels/edges/uncertainties to 12, passages to 800 characters, claims to 18, and sections/visuals to 12. It also clamps generated document locators into valid bounds before the older locator validator runs. This supersedes the stricter Stage 1 behavior and deserves review for silent evidence loss or false page attribution.
- Credential names currently recognized include `GEMINI_API_KEY`, `GEMINI_BACKUP_API_KEY` and legacy indexed backup variables. Current configuration resolves two populated credentials, the primary and unindexed backup. Do not assume the old three-key configuration remains populated.

`CHANGES.md` claims all 133 tests pass and three live benchmarks match. Those are reported results from the newer work; this handoff did not rerun the suite. Avoid repeating claims such as zero regressions or universal reliability based on three labels.

## Gemini incident history

Earlier primary and backup 1 keys passed minimal text generation, while backup 2 returned 403. Actual PDF intake often returned availability errors on the first two, followed by 403 on the third. All keys were attempted after failover fixes. Direct tests on the public Synopsis 02 PDF showed a small title-only PDF prompt returning 200, and the fuller prompt without schema returning 503. The final full-schema diagnostic was still running when later work arrived; do not invent its outcome.

The original circuit counted failures from hours earlier and forced repeated ten-minute waits before backups. Gemini failover was changed to per-key cooldowns and shared spacing, advancing eligible keys for transient, quota, timeout and credential errors. Request/format retry bounds remain. Latest work adds the paid OpenRouter Gemini fallback. A 403, 429 and 5xx require different diagnoses. Current transport historically reduces all 5xx to `temporary_service`, limiting precise attribution.

## Concrete runs and evidence

| Run | Role/result |
| --- | --- |
| `4297c3143c04406c965f4062ab59f2b6` | Original incomplete Synopsis 01; contradictory preliminary review, optional AP/version issue, invalid attempted quote, old 20-paid-attempt ceiling |
| `3e2ece7846b7494882fec43368fad62e` | Stage 8 live diagnostic; Acceptable, five cited sound criteria, stopped before export |
| `dd3060287e234404801d927b34b00bff` | New full Synopsis 01 benchmark; Acceptable |
| `c7eac76c6aa14274861d2242190088e9` | New full Synopsis 02 benchmark; Needs revision |
| `4a61f6b40ddb4926ae1c52c55efcc84a` | New full Synopsis 03 benchmark; Unacceptable |
| `64e3cd418b04429193fd9673c9b4f2ba` | Additional Synopsis 01 accepted rerun reported in CHANGES.md |
| `cad3bacc0533467ea95f8373b8ebcb33` | Synopsis 01 needs-revision variability reported in CHANGES.md |
| `95311c9b089941289c90fac1d04ac425` | Completed Knotify evaluation seen in the database |

The three benchmark IDs in `benchmarks_summary.json` were confirmed completed in the database during this handoff. The summary reports $0.0788 total paid usage and generated Word/PDF/JSON artifacts. Their expected verdicts are for external evaluation only. Synopsis 01 is ProtocolLens, 02 EventScope and 03 IntervalGuard. A proposed replication can be accepted without scientific novelty. Test-label threshold tuning is a repairable evaluation issue in 02. Runtime use of true event boundaries conflicts with online annotation-free inference in 03 and can require major redesign.

Knotify is a separate real-world two-page GitHub issue triage proposal at `C:\Users\Chinmay Panghri\Downloads\Knotify_AIML_Project_Proposal (1) (1).pdf`. CHANGES.md reports successful extraction of seven claims and one visual after PDF-estimation and clamping changes.

At handoff, `queue_slot.owner` was null. Two older Knotify records (`3cf97eb78edd41e8ae43f4fa7ef0709a` and `dec8eefe70e44bdab8f8ecfb146ae799`) still had `running` status with no stage. Investigate their provenance before changing or resuming them. No matching Synovate service processes appeared in the process check.

## Sensible continuation

On the next implementation request, inspect the live tree and queue again. Account for the new fallback, validator and cache-compatibility changes before relying on prior audits. Stage 9's dedicated audit is pending, including report integrity, citation fidelity, incomplete-report messaging, local download paths and report rebuild behavior. Use offline exports and HTTP checks with browser review left to the user. Update `IMPLEMENTATION_STATUS.md` with exact checks and limitations. Preserve the working tree and original reports. No shutdown action is pending from this handoff request.
