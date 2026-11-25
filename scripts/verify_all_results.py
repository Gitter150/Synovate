"""Read-only integrity and coverage audit of an isolated validation directory."""
import argparse
import hashlib
import json
import sqlite3
from pathlib import Path


def verify(directory):
    directory = Path(directory).resolve()
    connection = sqlite3.connect((directory / "app.sqlite").as_uri() + "?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    results = []
    try:
        for evaluation in connection.execute("SELECT id,status FROM evaluations ORDER BY created"):
            run = evaluation["id"]
            row = connection.execute("SELECT output FROM operations WHERE evaluation=? AND name='report'", (run,)).fetchone()
            if not row:
                results.append({"evaluation": run, "integrity": False, "reason": "No committed report"})
                continue
            report = json.loads(row[0])
            path = directory / "evaluations" / run / "report" / "v1"
            errors = []
            saved = path / "report.json"
            if not saved.is_file() or json.loads(saved.read_text(encoding="utf-8")) != report:
                errors.append("Report JSON differs from the committed assessment")
            formats = set()
            for artifact in connection.execute("SELECT format,sha256,size FROM artifacts WHERE evaluation=?", (run,)):
                formats.add(artifact["format"])
                file = path / ("report." + artifact["format"])
                if not file.is_file() or file.stat().st_size != artifact["size"] or hashlib.sha256(file.read_bytes()).hexdigest() != artifact["sha256"]:
                    errors.append(artifact["format"] + " artifact failed integrity")
            if formats != {"pdf", "docx"}:
                errors.append("Missing required export format")
            evidence = {item["id"] for item in report["evidence"] + report["proposal_evidence"]}
            works = {item["id"] for item in report["works"]}
            for item in [*report["comparisons"], *report["assertions"], *(report.get("review") or {}).get("judgments", [])]:
                if not set(item.get("evidence", [])) <= evidence:
                    errors.append("A report finding cites unknown evidence")
            for comparison in report["comparisons"]:
                if comparison["claim"] not in evidence or comparison["work"] not in works:
                    errors.append("Comparison has an unknown claim/work")
            results.append({"evaluation": run, "execution_status": evaluation["status"],
                "assessment_status": report["assessment_status"], "verdict": (report.get("review") or {}).get("verdict"),
                "comparisons": len(report["comparisons"]),
                "unresolved_comparisons": sum(c["relationship"] == "unknown" for c in report["comparisons"]),
                "integrity": not errors, "errors": sorted(set(errors))})
    finally:
        connection.close()
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", type=Path, required=True)
    args = parser.parse_args()
    results = verify(args.data_dir)
    print(json.dumps(results, indent=2))
    return 0 if results and all(row["integrity"] for row in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
