"""Project the evidence ledger into decisions a student can act on."""

import re


def academic_actions(judgments, synopsis_ids):
    actions = []
    seen = set()
    for finding in judgments:
        for row in [finding, *finding.get("additional_defects", [])]:
            if row["assessment"] not in ("revision", "substantial_defect"):
                continue
            repair = (row.get("repair_argument") or {}).get("repair", "").strip()
            evidence = [ref for ref in row["evidence"] if ref in synopsis_ids]
            if not repair or not evidence or repair.casefold() in seen:
                continue
            seen.add(repair.casefold())
            actions.append({
                "criterion": finding["criterion"],
                "change": repair,
                "reason": row.get("consequence") or row["reason"],
                "level": row["assessment"],
                "evidence": evidence,
            })
    return sorted(actions, key=lambda row: row["level"] != "substantial_defect")


def cited_repositories(report, synopsis):
    citations = []
    for work in report.get("works", []):
        if work["kind"] != "repo":
            continue
        name = re.escape(work["title"])
        link = re.compile(rf"https?://(?:www\.)?github\.com/{name}(?![\w-]|\.[\w.-])", re.I)
        claim = next(
            (row for row in synopsis if row.get("access") == "verified_passage"
             and link.search(row.get("passage", ""))),
            None,
        )
        source = next(
            (row for row in report.get("evidence", []) if row["work"] == work["id"] and row["access"] == "readme"),
            None,
        )
        if claim and source:
            citations.append({"work": work["id"], "evidence": [claim["id"], source["id"]]})
    return citations


def report_guidance(report):
    review = report.get("review") or {}
    synopsis = report.get("proposal_evidence", [])
    known = {row["id"] for row in synopsis}
    actions = academic_actions(review.get("judgments", []), known)
    cites = cited_repositories(report, synopsis)
    ideas, investigation = [], None
    screened = report.get("recommendations", []) if review.get("verdict") != "acceptable" else []
    if review.get("verdict") in ("needs_revision", "unacceptable"):
        ideas = report.get("novelty_directions", [])
        if not ideas and not screened and actions:
            action = actions[0]
            investigation = {
                "change": "Test whether the repaired approach offers a distinct contribution",
                "mechanism": action["change"],
                "experiment": (
                    "Compare the repaired approach with a cited baseline under the same data, inputs, and metrics. "
                    "Document any specific difference in behavior or capability that survives the comparison."
                ),
                "evidence": action["evidence"],
            }
    return {"academic_actions": actions, "ideas": ideas, "investigation": investigation,
            "cited_repositories": cites, "screened_recommendations": screened}
def assessment_interruption(report):
    if (report.get("review") or {}).get("verdict") or report.get("assessment_status") != "incomplete":
        return {}
    detail = report.get("incomplete_detail") or report.get("issue")
    if not detail:
        # Previously saved reports only exposed workflow blockers in their limitations.
        prefix = "Disputed rubric findings: "
        detail = next((item.removeprefix(prefix) for item in report.get("limitations", [])
                       if item.startswith(prefix)), None)
    return {
        "incomplete_reason": report.get("incomplete_reason") or ("operational" if detail else "substantive"),
        "incomplete_detail": detail,
    }


