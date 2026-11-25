from .domain import (
    Analysis,
    AssertionVerification,
    CandidateProposals,
    ComparisonVerification,
    CounterevidenceAudit,
    DefectCheck,
    MaterialChallenge,
    NoveltyDirections,
    PanelAssessment,
    Plan,
    Proposal,
    Review,
    RubricVerification,
)

DEMO_TEXT = """Offline demonstration: Priority-aware campus room booking

The project proposes a web scheduler for three shared teaching rooms.
It compares a FIFO queue with a priority queue using synthetic requests.
The priority rule favors teaching sessions while aging older requests.
The experiment measures wait time and the share of rejected bookings.
The team has eight weeks. No real room availability data is available.
"""


class DemoModels:
    """A scripted, explicit demonstration of the evaluation flow."""

    def direct(self, run, operation, schema, task, medium, content, *, locator_limit=None):
        assert schema is Proposal
        return dict(
            title="Priority-aware campus room booking",
            summary="A bounded scheduling prototype that compares FIFO with an aging priority queue.",
            sections=[
                dict(
                    name="Project design",
                    locator=3,
                    summary="Compare two scheduling policies for shared teaching rooms.",
                )
            ],
            claims=[
                dict(
                    text="Aging older requests is proposed to reduce starvation.",
                    locator=5,
                    kind="method",
                    origin="explicit",
                    passage="The priority rule favors teaching sessions while aging older requests.",
                )
            ],
            visuals=[],
            contradictions=[],
            unknowns=["Real demand data is unavailable."],
        )

    def reason(self, run, operation, schema, task, records, **kwargs):
        claim = f"{run}:S1"
        if schema is CandidateProposals:
            return {"candidates": []}
        if schema is PanelAssessment:
            review = self.reason(run, operation, Review, task, records)
            return {**{key: review[key] for key in ("originality", "engineering", "education", "candidates", "unresolved")},
                    "judgments": self.reason(run, operation, RubricVerification, task, records),
                    "contribution_basis": "educational", "material_comparisons": []}
        if schema is MaterialChallenge:
            details = self.reason(run, operation, DefectCheck, task, records)
            return {"findings": [{"concern_id": row["concern_id"], "criterion": row["criterion"],
                "decision": "confirmed", "reason": row["reason"], "synopsis_evidence": row["synopsis_evidence"],
                "defect": row} for row in details["defects"]]}
        if schema is Plan:
            return {
                "queries": [
                    {"source": "crossref", "terms": "priority aging starvation scheduling", "evidence": claim},
                    {"source": "github", "terms": "room booking priority scheduler", "evidence": claim},
                ]
            }
        if schema is Analysis:
            evidence = records["evidence"][0]
            return dict(
                comparisons=[
                    dict(
                        claim=claim,
                        work=evidence["work"],
                        relationship="partial_overlap",
                        reason="The synthetic source discusses aging as a scheduling mechanism.",
                        evidence=[evidence["id"]],
                        uncertainty=["Room booking is a different setting."],
                        shared_feature={"feature": "Queue aging", "synopsis_evidence": claim,
                            "synopsis_quote": "The priority rule favors teaching sessions while aging older requests.",
                            "source_evidence": evidence["id"],
                            "source_quote": "Aging can reduce starvation." if "Aging can reduce starvation." in evidence["passage"]
                                            else "Queue aging favors requests that wait longer"},
                        documented_contrast=None,
                    )
                ],
                gaps=["The workload omits real demand."],
                candidates=[],
                follow_up=[],
            )
        if schema is Review:
            return dict(
                reason="The proposed comparison is viable. Define workload assumptions and a fairness target.",
                originality="The project uses an established scheduling mechanism.",
                engineering="The proposal applies queue aging to room assignment.",
                education="The baseline comparison is a suitable systems exercise.",
                judgments={
                    key: dict(
                        assessment="revision" if key == "evaluation" else "sound",
                        reason="Define workload assumptions and a fairness target."
                        if key == "evaluation"
                        else "The proposal documents a bounded scheduling design.",
                        evidence=[claim],
                        assumptions=[],
                        observed_anchor=(
                            "The priority rule favors teaching sessions while aging older requests."
                            if key == "evaluation" else None
                        ),
                    )
                    for key in ("problem", "contribution", "technical", "feasibility", "evaluation")
                },
                candidates=[],
                unresolved=["Synthetic workloads limit real-world conclusions."],
            )
        if schema in (RubricVerification, DefectCheck):
            judgments = [
                {**item, "criterion": key}
                for key, item in self.reason(run, operation, Review, task, records)["judgments"].items()
            ]
            for item in judgments:
                revision = item.pop("assessment") == "revision"
                item.update(viable=not revision, defect=None, synopsis_evidence=item["evidence"], evidence=[])
                if revision:
                    item["synopsis_evidence"] = [f"{run}:T4"]
                    item["defect"] = {
                        "quotation": "The experiment measures wait time and the share of rejected bookings.",
                        "consequence": "The experiment cannot judge fairness without a target.",
                        "repair_scope": "within_design",
                        "repair": "Define a fairness target and measure it in the evaluation.",
                        "core_commitment": "Compare the scheduling policies.",
                        "core_effect": "The scheduling policies remain unchanged.",
                        "repair_impact": "adjust_existing_design",
                        "materiality": "breaks_commitment",
                        "central_evidence": f"{run}:T4",
                    }
            sound, defects = [], []
            for item in judgments:
                if schema is DefectCheck and item["criterion"] not in records["issues"]:
                    continue
                row = {key: item[key] for key in ("criterion", "reason", "synopsis_evidence")}
                if defect := item["defect"]:
                    detail = {key: defect[key] for key in (
                        ("consequence", "repair", "core_commitment", "core_effect", "repair_impact",
                         "central_evidence", "materiality")
                        if schema is DefectCheck else ("consequence",)
                    )}
                    defects.append({
                        **row, **detail,
                        "anchor_type": "quotation", "anchor": defect["quotation"],
                    })
                    if schema is DefectCheck:
                        defects[-1]["concern_id"] = next(row["id"] for row in records["concerns"]
                                                         if row["criterion"] == item["criterion"])
                else:
                    sound.append(row)
            if schema is RubricVerification:
                outcomes = {
                    row["criterion"]: {
                        "status": "sound", "reason": row["reason"],
                        "synopsis_evidence": row["synopsis_evidence"],
                    }
                    for row in sound
                }
                outcomes.update({
                    row["criterion"]: {
                        "status": "defect", "reason": row["reason"], "synopsis_evidence": row["synopsis_evidence"],
                        "defect": {key: row[key] for key in ("anchor_type", "anchor", "consequence")},
                    }
                    for row in defects
                })
                return outcomes
            return {"sound": sound, "defects": defects}
        if schema is CounterevidenceAudit:
            return {"findings": [
                {"criterion": row["criterion"], "concern_id": row["id"],
                 "decision": "confirmed", "reason": "The fairness target is still missing.",
                 "synopsis_evidence": [f"{run}:T4"]}
                for row in records["concerns"]
            ]}
        if schema is NoveltyDirections:
            return {"ideas": [{
                "mechanism": "Replay bursty and evenly spaced demand with the same room capacity.",
                "experiment": "Compare queue aging with FIFO under each demand pattern using wait time and rejection rates.",
                "synopsis_evidence": f"{run}:T4",
                "synopsis_quote": "The experiment measures wait time and the share of rejected bookings.",
                "sources": [records["evidence"][0]["id"]],
            }]}
        if schema is ComparisonVerification:
            return {"comparisons": [
                {"assertion": item["id"], "relationship": "partial_overlap",
                 "reason": "The synthetic source discusses aging as a scheduling mechanism.",
                 "evidence": item["primary_evidence"], "shared_feature": {
                    "feature": "Queue aging", "synopsis_evidence": claim,
                    "synopsis_quote": "The priority rule favors teaching sessions while aging older requests.",
                    "source_evidence": item["primary_evidence"][0],
                    "source_quote": "Aging can reduce starvation." if "Aging can reduce starvation." in
                        records["evidence"][0]["passage"] else "Queue aging favors requests that wait longer"}}
                for item in records["assertions"]
            ]}
        if schema is AssertionVerification:
            return {
                "qualified_inferences": [],
                "findings": [
                    {
                        "assertion": item["id"],
                        "status": "supported",
                        "reason": "Scripted demo verification.",
                    }
                    for item in records["assertions"]
                ]
            }
        raise ValueError("Unknown demonstration stage.")


class DemoResearch:
    def search(self, run, source, terms, purpose="discovery"):
        from .research import paper

        works = [
            paper(
                "Scheduling with priority aging (synthetic example)",
                identifier="demo:scheduling",
                text="Queue aging favors requests that wait longer and "
                "can reduce starvation in a static priority scheduler.",
                year=None,
            )
        ]
        return dict(
            id=f"demo:{source}",
            source=source,
            terms=terms,
            purpose=purpose,
            status="success",
            works=works if source == "crossref" else [],
            truncated=False,
            at=0,
        )

    def resolve_pdf(self, run, work):
        return []
