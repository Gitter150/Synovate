# Synovate

Synovate is a local synopsis-review workspace for undergraduate CSE projects. Upload one PDF, DOCX, or text synopsis, follow its evaluation through a durable sequential queue, inspect the supporting evidence, and download Word and PDF reports.

## Launch on Windows

Run the setup commands from this workspace in PowerShell.

```powershell
python -m pip install uv
python -m uv sync --locked --python 3.13
.\.venv\Scripts\synovate.exe doctor
```

Run the worker and the application in two PowerShell terminals, both from this directory.

```powershell
# Terminal 1
.\.venv\Scripts\synovate.exe worker

# Terminal 2
.\.venv\Scripts\synovate.exe serve
```

Open [Synovate on localhost](http://127.0.0.1:8765) and choose **Run offline demo**. It uses the same queue, LangGraph checkpoints, results API, and report renderer as uploaded evaluations, with scripted evidence and zero provider calls. If a prior evaluation is holding the queue, defer or cancel it from **Evaluations** to proceed. Closing a browser tab leaves the worker running. Restarting the worker resumes the current evaluation from its checkpoint.

- PDF uploads support one to three pages, including scans and diagrams. Uploads are capped at 8 MB.
- DOCX intake requires LibreOffice to preserve diagrams and layout. Install it separately or set `SYNOVATE_SOFFICE` to its executable. PDF and Word report downloads use the built-in renderers.
- The API listens only on loopback. State and artifacts live in `data/`. Keep that directory intact across restarts, since it holds the pilot ledger as well as the reports.

## Enable live evaluation

Use public or synthetic synopses for provider checks. Keep keys in the existing local `.env`. Stop the worker while performing the one-off checks.

1. Run `.\.venv\Scripts\synovate.exe doctor --live`. It checks model and key metadata without generating content.
2. Use an OpenRouter API key with a **non-resetting spending limit of USD 2 or less**. The configured key passed this check. The default pinned endpoint is `deepinfra/fp8` for `deepseek/deepseek-v4.1-flash-1017`. It passed the capped structured image smoke test with the streaming adapter. Provider or key changes require a new smoke check.
3. Use the Gemini keys already configured in `.env`. When the project's billing tier is unknown, Synovate counts the request's tokens and reserves the standard paid-rate estimate before generation. This reservation shares the existing smoke and pilot limits. Set `SYNOVATE_GEMINI_FREE_CONFIRMED=true` only if billing is disabled for every enabled Gemini project.
4. When you are ready to authorize the limited synthetic generation, run `.\.venv\Scripts\synovate.exe smoke gemini` and `.\.venv\Scripts\synovate.exe smoke router`. Both check structured output and a visual marker. The Router smoke spends from a persistent USD 0.10 smoke allowance shared with the daily and pilot caps.
5. Restart the worker with the same configuration. Submit one public synopsis and inspect its findings before running comparisons across cases.

`source-check` performs a separate bounded, journaled check of public retrieval. OpenAlex allowance calls check that the account has no prepaid funds and enough free allowance. Synovate uses explicit upstream pinning, a persistent local paid-request ledger, conservative unknown-charge reservations, and no automatic paid fallback.

To repeat the assessment of a run with saved research evidence, run the command below from this directory. It queues a new evaluation using the saved synopsis, research, comparison and any confirmed visual evidence. Fresh assessment calls use the current workflow and count against the same spending ledger. The source report remains available.

```powershell
.\.venv\Scripts\synovate.exe reassess <evaluation-id>
```

## Manual UI checklist

- Check the empty evaluations list on a fresh launch. At desktop and narrow widths, navigate with the keyboard through the file picker, constraints, buttons, report sections, and evidence disclosures. Try a long filename and a long related-paper title.
- Submit a supported file, try an invalid or oversized file, then replace it. Click **Start evaluation** twice quickly and refresh the progress page.
- Queue two evaluations. Confirm the second waits while the first owns the slot. Visit the second evaluation from **Evaluations**. Try cancel, defer, and requeue on the applicable states.
- Close the tab while the worker runs, reopen the same evaluation, and confirm its recorded stages are still available.
- Open the offline demo result. Expand citations and synopsis locators. Download both report formats and confirm they contain the same finding, comparisons, and evidence.
- Open the saved [live sample report](http://127.0.0.1:8765/?run=f7379cbd62564e448e98fd8e4d6a0260) in this workspace. Confirm that processing is complete, the report explains why there is no final verdict, and both downloads are available. For an interrupted run, confirm the blocker is readable and the applicable recovery controls are visible.

Browser and responsive checks are pending your review. See [implementation status](IMPLEMENTATION_STATUS.md) for the verified backend checks and live-provider limits.

## Non-browser checks

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check src tests scripts benchmarks
node --check src/synovate/static/app.js
node --check src/synovate/static/views.js
.\.venv\Scripts\python.exe scripts/check_fixtures.py
```

The three student-only benchmark inputs are allowlisted in [the benchmark guide](benchmarks/README.md). The score command analyzes existing fixed and hybrid runs with matching configurations and budgets. It does not send provider requests.

