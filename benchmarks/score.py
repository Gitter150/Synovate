"""Collect offline benchmark measurements from completed, independently produced runs."""

import argparse
import json
from pathlib import Path

from synovate.config import Settings
from synovate.storage import Store


def metrics(store, run):
    report = store.result(run, "report") or store.result(run, "partial")
    if not report:
        raise ValueError("This evaluation has no report.")
    row = store.get(run)
    if row["demo"]:
        raise ValueError("Scripted demo outcomes are excluded from benchmarks.")
    with store.db() as db:
        calls, tokens, spent = db.execute(
            "SELECT COUNT(*),COALESCE(SUM(tokens),0),COALESCE(SUM(charge),0) FROM attempts "
            "WHERE evaluation=? AND kind IN ('paid','model')",
            (run,),
        ).fetchone()
    judgments = (report.get("review") or {}).get("judgments", [])
    return {
        "mode": json.loads(row["config"])["research_mode"],
        "evaluation": run,
        "assessment": report["assessment_status"],
        "verdict": (report.get("review") or {}).get("verdict"),
        "works": len(report["works"]),
        "successful_searches": sum(a["status"] == "success" for a in report["searches"]),
        "failed_searches": sum(a["status"] == "failed" for a in report["searches"]),
        "recommendations": len(report["recommendations"]),
        "assertions_by_status": {
            state: sum(a.get("verification") == state for a in report["assertions"])
            for state in ("supported", "partially_supported", "unsupported", "uncertain")
        },
        "active_seconds": row["active_seconds"],
        "model_attempts": calls,
        "reserved_input_output_tokens": tokens,
        "charged_or_reserved_micro_usd": spent,
        "feasibility": next(
            (entry["assessment"] for entry in judgments if entry["criterion"] == "feasibility"), None
        ),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=["synopsis-01.pdf", "synopsis-02.pdf", "synopsis-03.pdf"])
    parser.add_argument("--fixed", required=True)
    parser.add_argument("--hybrid", required=True)
    args = parser.parse_args()
    store = Store(Settings.load())
    manifest = json.loads(
        (Path(__file__).parent / "evaluator" / "manifest.json").read_text(encoding="utf-8")
    )
    fixture = next(item for item in manifest["cases"] if item["input"] == args.case)
    results = []
    baseline = None
    for mode, run in (("fixed", args.fixed), ("hybrid", args.hybrid)):
        row = store.get(run)
        if row["sha256"] != fixture["sha256"]:
            parser.error("Evaluation input hash does not match the selected fixture.")
        config = json.loads(row["config"])
        if config.pop("research_mode") != mode or baseline is not None and baseline != config:
            parser.error("Runs must use the specified modes and identical models, versions and budgets.")
        baseline = config
        item = metrics(store, run)
        item["verdict_matches_provisional_key"] = (
            item["verdict"] == fixture["reference_judgment"]["verdict"]
            if item["assessment"] == "complete"
            else None
        )
        results.append(item)
    print(
        json.dumps(
            {
                "fixture": args.case,
                "rubric": manifest["rubric_version"],
                "runs": results,
                "pending_human_review": [
                    "relevant-work recall",
                    "claim support",
                    "false novelty",
                    "recommendation quality",
                    "justified disagreements",
                ],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
