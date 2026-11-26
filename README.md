# Synovate

Current implementation contract: [Prototype architecture, workflow 3](docs/PROTOTYPE_ARCHITECTURE.md). Internal dollar/token admission caps and mandatory smoke gates have been removed; usage is still recorded.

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

Open [Synovate on localhost](http://127.0.0.1:8765) and choose **Run offline demo**. It uses the same queue, LangGraph checkpoints, results API, and report renderer as uploaded evaluations, with scripted evidence and zero provider calls. An executing evaluation owns the slot; waiting and failed jobs do not block later uploads. Closing a browser tab leaves the worker running. Restarting the worker resumes the current evaluation from its checkpoint.

- PDF uploads support one to three pages, including scans and diagrams. Uploads are capped at 8 MB.
- DOCX intake requires LibreOffice to preserve diagrams and layout. Install it separately or set `SYNOVATE_SOFFICE` to its executable. PDF and Word report downloads use the built-in renderers.
- The API listens only on loopback. State and artifacts live in `data/`. Keep that directory intact across restarts, since it holds checkpoints, evidence, usage and reports.

## Live evaluation

Keep configured credentials in the existing `.env`. Direct Gemini reads native PDFs; if it is unavailable, the configured DeepSeek route receives rendered page images and available page text. The preferred OpenRouter provider can fail over to compatible providers. No internal dollar/token ceiling or smoke-test prerequisite blocks evaluation. Provider quotas, finite retries and cancellation still apply. Usage records include reported charges and uncertain reservations.

`doctor --live`, `smoke gemini`, `smoke router` and `source-check` are optional diagnostics. Stop the worker for one-off checks that share application storage. Use synthetic/public documents for capability diagnostics.

Identical website uploads reuse a compatible completed assessment. Select **Run a fresh evaluation** under team constraints to request fresh intake and research. A frozen reassessment preserves the saved synopsis, source evidence, checked comparisons and confirmed visuals while running a new assessment:

```powershell
.\.venv\Scripts\synovate.exe reassess <evaluation-id>
```

The source report remains available. Workflow-2 checkpoints are historical and cannot resume under workflow 3; their reports can still be downloaded or rebuilt without relabeling the saved rubric.

For isolated live validation on the synthetic allowlisted fixtures:

```powershell
.\.venv\Scripts\python.exe scripts/run_benchmarks.py --data-dir data/validation/my-run
.\.venv\Scripts\python.exe scripts/run_benchmarks.py --inputs benchmarks/inputs/synopsis-01.pdf --data-dir data/validation/frozen-run --repeats 3 --frozen
```

Each destination must be a new empty directory. The runner does not clear or cancel application jobs. Execution completion, verdict agreement, comparisons, reasons and usage are reported separately in `results.json`.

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

The three student-only benchmark inputs are allowlisted in [the benchmark guide](benchmarks/README.md). The score command analyzes existing fixed and hybrid runs with matching workflow and model configurations. It does not send provider requests.

