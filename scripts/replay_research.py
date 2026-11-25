"""Recheck public development inputs using saved research and fresh intake/judgment."""
import argparse
import json
import logging
import sqlite3
from pathlib import Path
from uuid import uuid4

from run_benchmarks import execute, summarize

from synovate.config import Settings
from synovate.storage import Store, digest, fingerprint
from synovate.workflow import submit_frozen_assessment


def research_packet(source, run):
    """Allowlist research outputs only; never import old judgments or evaluator labels."""
    with sqlite3.connect((source / "app.sqlite").as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        row = db.execute("SELECT id,filename,sha256,extension,constraints FROM evaluations WHERE id=?", (run,)).fetchone()
        if not row or row["filename"] not in {f"synopsis-0{i}.pdf" for i in (1, 2, 3)}:
            raise ValueError("Only public development fixtures are eligible for this diagnostic.")
        expected = Path("benchmarks/inputs") / row["filename"]
        raw = (source / "submissions" / run / ("input." + row["extension"])).read_bytes()
        if digest(raw) != row["sha256"] or digest(expected.read_bytes()) != row["sha256"]:
            raise ValueError("The source input differs from the public fixture.")
        def get(name):
            found = db.execute("SELECT output FROM operations WHERE evaluation=? AND name=?", (run, name)).fetchone()
            return json.loads(found[0]) if found else None
        verified = get("verified") or {}
        index = verified.get("round", 1 if get("works:1") else 0)
        works = get(f"effective_works:{index}") or get(f"works:{index}")
        searches = [item for n in range(index + 1) for item in (get(f"discovery:{n}") or [])]
        packet = {"plan": get("plan"), "discovery:0": searches, "works:0": works}
        if not works or not searches:
            raise ValueError("The source has no saved research packet.")
        provenance = {"source": run, "input_sha256": row["sha256"], "research_sha256": fingerprint(packet),
                      "scope": "Saved research; fresh intake, comparison, assessment and verification"}
        return dict(row), raw, packet, provenance


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-data-dir", type=Path, default=Path("data"))
    parser.add_argument("--data-dir", type=Path, required=True)
    parser.add_argument("--runs", nargs="+", required=True)
    parser.add_argument("--frozen-repeats", type=int, choices=range(1, 4), default=1,
                        help="Total trials per input; later trials hold the first trial's evidence fixed")
    args = parser.parse_args()
    source, target = args.source_data_dir.resolve(), args.data_dir.resolve()
    if target == source or target.exists() and any(target.iterdir()):
        parser.error("Use a new empty destination, separate from source storage.")
    settings = Settings.load()
    packets = [research_packet(source, run) for run in args.runs]
    store = Store(Settings(target, {**settings.values, "SYNOVATE_RESEARCH_MODE": "fixed"}))
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    results = []
    for row, raw, packet, provenance in packets:
        def seed(new_run):
            def remap(value):
                if isinstance(value, str) and value.startswith((row["id"] + ":", "counter:" + row["id"] + ":")):
                    return value.replace(row["id"], new_run, 1)
                if isinstance(value, list):
                    return [remap(item) for item in value]
                if isinstance(value, dict):
                    return {key: remap(item) for key, item in value.items()}
                return value
            return {**remap(packet), "research_snapshot": provenance}
        run = store.submit(uuid4().hex, row["filename"], raw, row["extension"], row["constraints"], seed=seed)
        first = run
        for trial in range(args.frozen_repeats):
            if trial:
                if store.get(first)["status"] != "completed":
                    break
                run = submit_frozen_assessment(store, first, uuid4().hex)
            execute(store, run, 3600)
            result = summarize(store, run, row["filename"], "frozen" if trial else "research-replay")
            result.update(provenance=provenance, trial=trial + 1)
            results.append(result)
            (target / "results.json").write_text(json.dumps(results, indent=2), encoding="utf-8")
            print(json.dumps({key: result[key] for key in ("evaluation_id", "filename", "status", "verdict", "verdict_match")}))
    return 0 if all(row["status"] == "completed" and row["verdict_match"] for row in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
