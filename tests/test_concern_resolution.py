import pytest
from pydantic import ValidationError

from synovate.assessment import (
    RUBRIC,
    adjudicate,
    anchor_confirmations,
    apply_concern_decisions,
    challenged_findings,
    concern_records,
    inconsistent_provisional_review,
    record_unresolved_concerns,
    rubric_judgments,
)
from synovate.domain import DefectCheck, Review, RubricVerification
from synovate.guidance import assessment_interruption


def issue(identifier, anchor="A documented commitment"):
    return {"id": identifier, "reason": "An alleged gap", "evidence": ["run:T1"],
            "basis": "omission", "quotation": anchor}


def decision(identifier, verdict, evidence="run:T1", criterion="technical"):
    return {"concern_id": identifier, "criterion": criterion, "decision": verdict,
            "reason": "The plan already explains how to meet this requirement.",
            "synopsis_evidence": [evidence]}


def test_inconsistent_provisional_review_cannot_displace_independent_findings():
    review = {"verdict": "acceptable", "judgments": [
        {"criterion": key, "assessment": "substantial_defect", "reason": "Review",
         "evidence": ["run:T1"]} for key in ("technical", "evaluation")
    ]}
    observed = issue("grounded")
    independent = [{"criterion": "technical", "concern": observed["id"],
                    "pending_defect": observed, "evidence": observed["evidence"], "reason": observed["reason"]}]
    assert inconsistent_provisional_review(review)
    concerns = concern_records("run", challenged_findings(review, independent, {"run:T1"}))
    assert list(concerns) == ["grounded"]
    assert challenged_findings(review, [], {"run:T1"}) == {}


def test_dismissal_uses_existing_citations_and_requires_every_concern_to_be_resolved():
    concerns = concern_records("run", {"technical": {"proposed_defects": [issue("one"), issue("two")]}})
    valid = decision("one", "dismissed")
    invalid = [decision("unknown", "dismissed"), decision("two", "dismissed", "other:T1"),
               decision("two", "dismissed", criterion="evaluation")]
    remaining, confirmed, sound = apply_concern_decisions(concerns, [valid, *invalid], {"run:T1"})
    assert list(remaining) == ["two"]
    assert not confirmed and not sound
    remaining, _, sound = apply_concern_decisions(concerns, [valid, decision("two", "dismissed")], {"run:T1"})
    assert not remaining
    assert len(sound) == 1 and sound[0]["synopsis_evidence"] == ["run:T1"]


def test_duplicate_or_unresolved_decisions_cannot_approve_a_concern():
    concerns = concern_records("run", {"technical": {"proposed_defects": [issue("one"), issue("two")]}})
    findings = [decision("one", "confirmed"), decision("one", "dismissed"), decision("two", "unresolved")]
    remaining, confirmed, sound = apply_concern_decisions(concerns, findings, {"run:T1"})
    assert remaining == concerns and not confirmed and not sound


def test_confirmation_keeps_the_original_anchor_and_optional_work_cannot_become_a_defect():
    concerns = concern_records("run", {"technical": {"proposed_defects": [issue("one")]}})
    _, confirmed, _ = apply_concern_decisions(concerns, [decision("one", "confirmed")], {"run:T1"})
    detail = {"concern_id": "one", "criterion": "technical", "materiality": "breaks_commitment",
              "anchor": "Invented replacement", "anchor_type": "quotation", "synopsis_evidence": ["run:T2"]}
    result, = anchor_confirmations([detail], confirmed)
    assert result["anchor"] == "A documented commitment" and result["anchor_type"] == "omission"
    assert result["synopsis_evidence"] == ["run:T1", "run:T2"]
    assert not list(anchor_confirmations([{**detail, "materiality": "optional_improvement"}], confirmed))


def test_interrupted_reports_distinguish_a_workflow_blocker_from_evidence_uncertainty():
    report = {"assessment_status": "incomplete", "review": {"verdict": None}}
    detail = "The persistent spending limit prevents this request."
    assert assessment_interruption(report) == {"incomplete_reason": "substantive", "incomplete_detail": None}
    old = {**report, "limitations": ["Disputed rubric findings: " + detail]}
    assert assessment_interruption(old) == {"incomplete_reason": "operational", "incomplete_detail": detail}
    assert not assessment_interruption({**old, "review": {"verdict": "needs_revision"}})


def test_rubric_requires_all_five_slots_and_displays_explicit_uncertainty():
    sound = {"status": "sound", "reason": "The design is supported.", "synopsis_evidence": ["run:T1"]}
    panel = {key: sound for key in RUBRIC["criteria"]}
    del panel["feasibility"]
    with pytest.raises(ValidationError, match="feasibility"):
        RubricVerification.model_validate(panel)
    panel["feasibility"] = {"status": "uncertain", "reason": "Resources are not specified.", "synopsis_evidence": []}
    rows = {row["criterion"]: row for row in rubric_judgments(RubricVerification.model_validate(panel).model_dump())}
    assert rows["feasibility"]["viable"] is None
    assert rows["feasibility"]["reason"] == "Resources are not specified."
    assert rows["technical"]["viable"] is True


def test_provisional_repairs_require_a_complete_anchor_but_grounded_repairs_keep_existing_evidence():
    repair = {"criterion": "technical", "reason": "Grounded concern", "synopsis_evidence": ["run:T1"],
              "concern_id": "provisional", "anchor": "The proposed protocol", "consequence": "Biased estimates",
              "materiality": "breaks_commitment", "repair": "Use held-out data", "core_commitment": "Compare methods",
              "core_effect": "The comparison remains", "repair_impact": "adjust_existing_design",
              "central_evidence": "run:T1"}
    context = {"provisional_concerns": {"provisional"}}
    with pytest.raises(ValidationError, match="requires both anchor and anchor_type"):
        DefectCheck.model_validate({"sound": [], "defects": [repair]}, context=context)
    repaired = {**repair, "anchor_type": "quotation"}
    assert DefectCheck.model_validate({"sound": [], "defects": [repaired]}, context=context).defects[0].anchor_type
    grounded = {**repair, "concern_id": "grounded", "anchor": None}
    assert DefectCheck.model_validate({"sound": [], "defects": [grounded]}, context=context).defects[0].anchor is None


def test_preliminary_review_requires_each_criterion_and_cannot_assign_a_verdict():
    finding = {"assessment": "sound", "reason": "Supported.", "evidence": ["run:T1"], "assumptions": []}
    review = {key: "Provisional" for key in ("reason", "originality", "engineering", "education")}
    review.update(judgments={key: finding for key in RUBRIC["criteria"]}, candidates=[], unresolved=[])
    assert Review.model_validate(review).judgments.feasibility.assessment == "sound"
    with pytest.raises(ValidationError, match="verdict"):
        Review.model_validate({**review, "verdict": "acceptable"})
    review["judgments"].pop("feasibility")
    with pytest.raises(ValidationError, match="feasibility"):
        Review.model_validate(review)


def test_only_grounded_preliminary_observations_can_open_a_concern():
    judgment = {"criterion": "technical", "assessment": "revision", "reason": "Verify inputs.",
                "evidence": ["run:T1"]}
    review = {"rubric_contract": 2, "verdict": None, "judgments": [judgment]}
    assert not challenged_findings(review, [], {"run:T1"})
    judgment["observed_anchor"] = "The system uses the submitted score."
    concerns = concern_records("run", challenged_findings(review, [], {"run:T1"}))
    assert next(iter(concerns.values()))["quotation"] == judgment["observed_anchor"]


def test_verified_minor_repair_cannot_hide_a_second_unresolved_material_concern():
    repaired = {"criterion": "technical", "assertion": "rubric:technical", "assessment": "revision",
                "reason": "Use independent validation.", "consequence": "Optimistic estimates.",
                "concern_id": "repaired", "evidence": ["run:T1"]}
    concerns = {"repaired": {"criterion": "technical", "evidence": ["run:T1"]},
                "pending": {"criterion": "technical", "evidence": ["run:T2"]}}
    review = {"candidates": []}
    final = [repaired]
    assert record_unresolved_concerns(final, concerns, concerns) == ["pending"]
    assert repaired["evidence"] == ["run:T1", "run:T2"]
    _, complete = adjudicate("run", {"comparisons": [], "candidates": []}, review,
                             {"judgments": final, "findings": []}, [], [], [])
    assert not complete and review["verdict"] is None
