"""Isolated live validation. Expected labels never enter model requests."""
import argparse
import json
import logging
import time
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from synovate.config import Settings
from synovate.intake import validate_upload
from synovate.storage import Store
from synovate.workflow import submit_frozen_assessment, worker

EXPECTED = {"synopsis-01.pdf": "acceptable", "synopsis-02.pdf": "needs_revision",
            "synopsis-03.pdf": "unacceptable"}


def summarize(store, run, filename, mode):
    report = store.result(run, "report") or store.result(run, "partial") or {}
    row = store.get(run)
    verdict = (report.get("review") or {}).get("verdict")
    with store.db() as db:
        usage = db.execute("SELECT COUNT(*),SUM(tokens),SUM(CASE WHEN kind='paid' THEN charge ELSE 0 END) "
                           "FROM attempts WHERE evaluation=?", (run,)).fetchone()
        routes = [json.loads(r[0]) for r in db.execute("SELECT output FROM operations WHERE evaluation=? "
                  "AND name LIKE 'route:attempt:%'", (run,))]
    return {"evaluation_id": run, "filename": filename, "mode": mode, "status": row["status"],
            "error": row["error"], "assessment_status": report.get("assessment_status"), "verdict": verdict,
            "expected_verdict": EXPECTED.get(filename),
            "verdict_match": verdict == EXPECTED[filename] if filename in EXPECTED else None,
            "attempts": usage[0], "tokens_recorded": usage[1] or 0,
            "paid_recorded_or_reserved_usd": (usage[2] or 0) / 1_000_000,
            "provider_routes": routes,
            "comparisons": [{"claim": c["claim"], "work": c["work"], "relationship": c["relationship"],
                             "reason": c["reason"]} for c in report.get("comparisons", [])],
            "judgments": (report.get("review") or {}).get("judgments", []),
            "report_directory": str(store.directory(run).resolve())}


def execute(store, run, wait_seconds):
    deadline = time.monotonic() + wait_seconds
    while time.monotonic() < deadline:
        worker(store, once=True)
        row = store.get(run)
        if row["status"] in ("completed", "failed", "needs_input", "cancelled"):
            return
        if row["status"] == "waiting_retry":
            if not row["retry_at"] or row["retry_at"] >= deadline - time.monotonic() + time.time():
                return
        time.sleep(.5)
    # This is a harness deadline between bounded calls, not a new workflow token/cost cap.
    store.request(run, "cancel")
    with store.db(True) as db:
        store.apply_actions(db)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", nargs="+", type=Path,
                        default=[Path(f"benchmarks/inputs/synopsis-0{i}.pdf") for i in (1, 2, 3)])
    parser.add_argument("--data-dir", type=Path)
    parser.add_argument("--repeats", type=int, choices=range(1, 6), default=1)
    parser.add_argument("--frozen", action="store_true", help="Reassess first-run evidence on subsequent trials")
    parser.add_argument("--wait-seconds", type=int, default=3600)
    args = parser.parse_args(argv)
    configured = Settings.load()
    target = (args.data_dir or Path("data/validation") /
              datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")).resolve()
    if target == configured.root or target.exists() and any(target.iterdir()):
        parser.error("Use a new, empty validation directory, separate from the application's storage.")
    for path in args.inputs:
        if not path.is_file():
            parser.error(f"Input not found: {path}")
    store = Store(Settings(target, configured.values))
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
        handlers=[logging.FileHandler(target / "validation.log", encoding="utf-8"), logging.StreamHandler()])
    logging.getLogger("httpx").setLevel(logging.WARNING)
    results = []
    for path in args.inputs:
        source = None
        for trial in range(args.repeats):
            if args.frozen and trial:
                if source is None:
                    break
                run = submit_frozen_assessment(store, source, uuid4().hex)
                mode = "frozen"
            else:
                raw = path.read_bytes()
                name, extension = validate_upload(path.name, raw)
                run = store.submit(uuid4().hex, name, raw, extension, "")
                mode = "full"
            execute(store, run, args.wait_seconds)
            result = summarize(store, run, path.name, mode)
            result["trial"] = trial + 1
            results.append(result)
            if trial == 0 and result["status"] == "completed":
                source = run
            (target / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
            print(json.dumps({k: result[k] for k in ("evaluation_id", "filename", "mode", "status", "verdict",
                                                     "verdict_match", "paid_recorded_or_reserved_usd")}))
    success = bool(results) and all(r["status"] == "completed" and r["assessment_status"] == "complete"
                                  and r["verdict_match"] is not False for r in results)
    return 0 if success else 1


if __name__ == "__main__":
    raise SystemExit(main())
