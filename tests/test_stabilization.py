import hashlib
import json
from pathlib import Path

import httpx
import pytest
from pydantic import ValidationError

from synovate.assessment import (
    adjudicate,
    apply_comparison_checks,
    challenge_judgments,
    checks,
    comparison_inputs,
    final_judgments,
    recover_comparison_sources,
    resolve_judgments,
)
from synovate.config import Blocked, Settings
from synovate.domain import Probe, RubricCriterion
from synovate.evidence import evidence_packet
from synovate.guidance import report_guidance
from synovate.intake import pdf_text_index, synopsis_text_evidence
from synovate.models import Models
from synovate.reader import page_batches, work_evidence
from synovate.research import Research, fuse, paper, public_citation_queries
from synovate.storage import Store, atomic, fingerprint
from synovate.transport import Transport
from synovate.workflow import Evaluation, submit_frozen_assessment


def test_explicit_research_citations_are_bounded_and_rank_above_generic_hits():
    text = ("https://arxiv.org/html/2109.05257v2 https://arxiv.org/pdf/2109.05257 "
            "https://arxiv.org/abs/1803.03639 https://doi.org/10.1145/3534678.3539339.")
    assert public_citation_queries(text) == [
        {"source": "arxiv-id", "terms": "2109.05257,1803.03639"},
        {"source": "crossref-id", "terms": "10.1145/3534678.3539339"},
    ]
    cited, generic = paper("A cited paper"), paper("A generic keyword hit")
    results, _ = fuse([
        {"id": "broad", "source": "crossref", "works": [generic]},
        {"id": "exact", "source": "arxiv-id", "works": [cited]},
    ], "run", limit=1)
    assert results[0]["title"] == cited["title"]


def test_lookups_send_exact_citation_ids_and_return_normalized_works(tmp_path):
    def respond(request):
        if request.url.host == "export.arxiv.org":
            assert request.url.params["id_list"] == "2109.05257"
            assert "search_query" not in request.url.params
            return httpx.Response(200, content=(
                '<feed xmlns="http://www.w3.org/2005/Atom"><entry>'
                '<id>https://arxiv.org/abs/2109.05257v2</id><title>Exact preprint</title>'
                '<summary>Citable abstract.</summary></entry></feed>'
            ).encode())
        assert request.url.path.endswith("/works/10.1145/3534678.3539339")
        return httpx.Response(200, json={"message": {
            "title": ["Exact DOI record"], "URL": "https://doi.org/10.1145/3534678.3539339",
            "DOI": "10.1145/3534678.3539339",
        }})

    store = Store(Settings(tmp_path, {}))
    run = store.submit("exact", "input.txt", b"project", "txt", "")
    assert store.claim() == run
    with httpx.Client(transport=httpx.MockTransport(respond)) as client:
        research = Research(store, Transport(client))
        assert research.search(run, "arxiv-id", "2109.05257")["works"][0]["title"] == "Exact preprint"
        assert research.search(run, "crossref-id", "10.1145/3534678.3539339")["works"][0]["title"] == "Exact DOI record"


def test_report_keeps_actionable_repairs_even_when_novelty_screening_has_no_result():
    report = {
        "review": {"verdict": "needs_revision", "judgments": [
            {"criterion": "evaluation", "assessment": "revision", "reason": "Biased estimate.",
             "evidence": ["T1"], "repair_argument": {"repair": "Reserve a separate test set."}},
            {"criterion": "technical", "assessment": "uncertain", "reason": "No firm evidence.",
             "evidence": ["T1"], "repair_argument": {"repair": "Invented repair."}},
        ]},
        "proposal_evidence": [{"id": "T1", "access": "verified_passage",
                               "passage": "See https://github.com/example/baseline."}],
        "works": [{"kind": "repo", "title": "example/baseline", "id": "W1"}],
        "evidence": [{"id": "E1", "work": "W1", "access": "readme"}],
    }
    guidance = report_guidance(report)
    assert [a["change"] for a in guidance["academic_actions"]] == ["Reserve a separate test set."]
    assert guidance["ideas"] == [] and guidance["investigation"]["evidence"] == ["T1"]
    assert guidance["cited_repositories"] == [{"work": "W1", "evidence": ["T1", "E1"]}]
    # A similarly prefixed repository name must not satisfy the link match.
    assert report_guidance({**report, "works": [{"kind": "repo", "title": "example/base", "id": "W1"}]})[
        "cited_repositories"
    ] == []


def test_middle_text_is_retained_and_selected_as_a_complete_span():
    original = " ".join(["common planning details"] * 450 + ["Unique tracking discontinuity"] + ["general project notes"] * 450)
    chunks = synopsis_text_evidence("run", "pdf", {1: original})
    assert " ".join(item["passage"] for item in chunks) == original
    selected, coverage = evidence_packet(list(reversed(chunks)), ["tracking discontinuity"], 5_200, max_records=1)
    decisive = next(item for item in chunks if "Unique tracking discontinuity" in item["passage"])
    assert selected == [decisive]
    assert not coverage["complete"] and decisive["id"] not in coverage["omitted"]


def test_later_paper_observations_and_referenced_windows_are_available():
    observations = [
        dict(page=i, section="Method", description="", quotation=f"Observed method {i}.",
             visual=False, image_sha256="image", unknowns=[])
        for i in range(1, 9)
    ]
    work = dict(id="run:W1", kind="paper", text="", reading={
        "sha256": "version", "url": "https://example.org/source.pdf", "observations": observations,
    })
    records = work_evidence([work])
    expected, _ = evidence_packet(records, ["observed method"], 5_000)
    assert len(expected) == 8
    work["reading"]["observations"].reverse()
    assert {item["id"] for item in work_evidence([work])} == {item["id"] for item in records}
    windows = list(page_batches(22))
    assert set(sum(windows, [])) == set(range(1, 23))


def test_source_without_a_readable_passage_cannot_establish_a_method_difference():
    work, evidence, claim = "run:W1", "run:W1:E1", "run:S1"
    analysis = {"comparisons": [{
        "claim": claim, "work": work, "evidence": [evidence], "relationship": "supported_difference",
        "reason": "The paper uses a different method.", "uncertainty": [],
    }], "candidates": [], "gaps": []}
    review = {"judgments": [], "candidates": [], "originality": "", "engineering": "", "education": ""}
    checks(analysis, review, [{"id": claim}], [{"id": evidence, "work": work, "access": "metadata_only"}],
           [{"id": work}], "run")
    assert analysis["comparisons"][0]["relationship"] == "unknown"
    assert analysis["comparisons"][0]["uncertainty"]


def test_unresolved_comparison_keeps_the_verified_evidence_explanation():
    run, claim, work, evidence = "run", "run:S1", "run:W1", "run:W1:E1"
    analysis = {"comparisons": [{
        "claim": claim, "work": work, "evidence": [evidence], "relationship": "unknown",
        "reason": "reserved", "uncertainty": ["The implementation was not inspected."],
    }], "candidates": []}
    review = {"judgments": [], "candidates": []}
    refs = [{"id": evidence, "work": work, "access": "readme"}]
    assertions = checks(analysis, {**review, "originality": "", "engineering": "", "education": ""},
                        [{"id": claim}], refs, [{"id": work}], run)
    comparison = assertions[0]
    assert (comparison["relationship"], comparison["claim"], comparison["work"]) == ("unknown", claim, work)
    reason = "The README documents a scoring API. Its excerpts do not establish a training API."
    verification = {"findings": [{"assertion": comparison["id"], "status": "supported", "reason": reason}],
                    "judgments": []}
    adjudicate(run, analysis, review, verification, [], [], [comparison], {claim, evidence})
    finding = analysis["comparisons"][0]
    assert finding["relationship"] == "unknown" and finding["reason"] == reason
    assert finding["uncertainty"] == ["The implementation was not inspected."]


def test_comparison_cannot_cite_a_different_work_as_its_evidence():
    claim, work, evidence = "run:S1", "run:W1", "run:W2:E1"
    analysis = {"comparisons": [{
        "claim": claim, "work": work, "evidence": [evidence], "relationship": "overlap",
        "reason": "They share a method.", "uncertainty": [],
    }], "candidates": []}
    review = {"judgments": [], "candidates": [], "originality": "", "engineering": "", "education": ""}
    assertions = checks(analysis, review, [{"id": claim}],
                        [{"id": evidence, "work": "run:W2", "access": "full_text"}],
                        [{"id": work}, {"id": "run:W2"}], "run")
    assert analysis["comparisons"][0]["relationship"] == "unknown"
    assert analysis["comparisons"][0]["evidence"] == [] and assertions[0]["evidence"] == [claim]


def test_comparison_checks_can_recover_a_draft_with_no_meaningful_reason():
    draft = {"id": "run:C1", "claim": "run:S1", "work": "run:W1",
             "primary_evidence": ["E1", "E2"], "evidence": ["run:S1", "E1", "E2"],
             "type": "comparison", "text": "test"}
    sources = {"E1": {"access": "readme", "passage": "Both use documented time slots."}}
    selected, = comparison_inputs([draft], {"run:S1"}, sources)
    assert selected["evidence"] == ["run:S1", "E1"] and selected["primary_evidence"] == ["E1"]
    assert "text" not in selected
    analysis = {"comparisons": [{"assertion": "run:C1", "relationship": "unknown", "reason": "test", "evidence": ["E1"]}]}
    finding = {"assertion": "run:C1", "relationship": "partial_overlap", "reason": "Both use documented time slots.",
        "shared_feature": {"feature": "Time slots", "synopsis_quote": "Use time slots.", "synopsis_evidence": "run:S1",
                           "source_quote": "Both use documented time slots.", "source_evidence": "E1"}}
    for refs, status in [(["E2"], "uncertain"), (["E1"], "supported")]:
        support, = apply_comparison_checks(analysis, [draft], [{**finding, "evidence": refs}], sources, {"run:S1": "Use time slots."})
        assert support["status"] == status
    assert analysis["comparisons"][0]["relationship"] == "partial_overlap"
    assert analysis["comparisons"][0]["reason"] == finding["reason"]


def test_wrong_draft_citation_can_be_replaced_from_the_named_works_inventory():
    assertion = {"claim": "run:S1", "work": "run:W1", "primary_evidence": [], "evidence": ["run:S1"]}
    evidence = [
        {"id": "wrong", "work": "run:W2", "access": "full_text", "passage": "A dispatch schedule."},
        {"id": "metadata", "work": "run:W1", "access": "metadata_only", "passage": "A dispatch schedule."},
        {"id": "primary", "work": "run:W1", "access": "readme", "passage": "Computes a dispatch schedule."},
    ]
    recover_comparison_sources([assertion], evidence, [{"id": "run:S1", "text": "Compute a dispatch schedule."}])
    assert assertion["primary_evidence"] == ["primary"]
    assert assertion["evidence"] == ["run:S1", "primary"]
    analysis = {"comparisons": [{"assertion": "run:C1"}]}
    assertion["id"] = "run:C1"
    sources = {"primary": evidence[-1]}
    model = {"assertion": "run:C1", "relationship": "overlap", "reason": "Matches", "evidence": ["primary"]}
    apply_comparison_checks(analysis, [assertion], [model], sources, {"run:S1": "Compare dispatch schedules."})
    assert analysis["comparisons"][0]["relationship"] == "unknown"


def test_visual_confirmation_without_prose_transcription_stays_unconfirmed(tmp_path, monkeypatch):
    store = Store(Settings(tmp_path, {}))
    raw = b"Frozen document fixture"
    run = store.submit("visual-prose", "synopsis.pdf", raw, "pdf", "", prepared=raw)
    job = Evaluation(store, run, Transport())
    from synovate.storage import digest

    job.save("proposal", {"manifest": [{"document_sha256": digest(raw)}]})
    monkeypatch.setattr("synovate.reader.render_original_page", lambda *_: b"rendered page")
    visual_id, prose_id = f"{run}:V1", f"{run}:S1"
    monkeypatch.setattr(job.models, "reason", lambda *_, **__: {
        "confirmed": [visual_id, prose_id], "uncertainties": [], "transcription": {},
    })
    locators = [{"id": ref, "medium": "pdf", "locator": 1, "access": access, "text": "Observation"}
                for ref, access in [(visual_id, "visual_observation"), (prose_id, "model_observation")]]
    review, unconfirmed = job.review_visuals(locators, {visual_id, prose_id})
    assert unconfirmed == {prose_id}
    assert [row["id"] for row in review["records"]] == [visual_id]


@pytest.mark.parametrize(("quote", "expected"), [("Computes overlap.", "partial_overlap"), ("Invented.", "unknown")])
@pytest.mark.parametrize("proof_field", ["shared_feature", "documented_contrast"])
def test_grounded_feature_can_be_credited_without_equating_the_whole_design(quote, expected, proof_field):
    claim, passage, identifier = "run:S1", "run:W1:E1", "run:C1"
    proposal = {claim: "It computes overlap in a new interface."}
    sources = {passage: {"access": "readme", "passage": "Computes overlap."}}
    analysis = {"comparisons": [{"assertion": identifier, "relationship": "unknown"}]}
    assertion = {"id": identifier, "claim": claim, "evidence": [claim, passage], "primary_evidence": [passage]}
    model_output = {"assertion": identifier, "relationship": "unknown", "reason": "The interface is unresolved.",
                    "evidence": [passage], proof_field: {
                        "feature": "Overlap scoring", "synopsis_quote": "computes overlap", "synopsis_evidence": claim,
                        "source_quote": quote, "source_evidence": passage,
                    }}
    apply_comparison_checks(analysis, [assertion], [model_output], sources, proposal)
    if expected == "partial_overlap" and proof_field == "documented_contrast":
        expected = "documented_contrast"
    assert analysis["comparisons"][0]["relationship"] == expected
    assert "The interface is unresolved." in analysis["comparisons"][0]["reason"]


@pytest.mark.parametrize(("impact", "commitment", "severity"), [
    ("narrow_claim", "Improves dispatch reliability.", "revision"),
    ("replace_central_mechanism", "The only planner uses tomorrow's schedule as an input.", "substantial_defect"),
    ("replace_central_mechanism", "This invented mechanism is not in the proposal.", "uncertain"),
])
@pytest.mark.parametrize("materiality", ["breaks_commitment", "optional_improvement"])
def test_repair_impact_distinguishes_claim_adjustment_from_mechanism_replacement(
    impact, commitment, severity, materiality
):
    ref = "run:T1"
    quote = "The only planner uses tomorrow's schedule as an input."
    response = {"sound": [], "defects": [{
        "criterion": "technical", "reason": "The advertised operation does not hold.",
        "synopsis_evidence": [ref], "anchor_type": "quotation", "anchor": quote,
        "consequence": "The planner cannot run on newly arriving work.",
        "repair": "Change the submitted plan.", "core_commitment": commitment,
        "core_effect": "Address the dispatch claim.", "central_evidence": ref, "repair_impact": impact,
        "materiality": materiality,
    }]}
    rows = final_judgments("run", list(challenge_judgments(response)), {ref: quote}, {ref}, set())
    finding = next(row for row in resolve_judgments(rows, rows, {"technical"}, require_repair=True)
                   if row["criterion"] == "technical")
    assert finding["assessment"] == (
        "sound" if materiality == "optional_improvement" and impact == "narrow_claim" else severity
    )


@pytest.mark.parametrize(("role", "grounded", "severity"), [
    ("operational_output", True, "substantial_defect"),
    ("operational_output", False, "revision"),
    ("calibration_or_evaluation", True, "revision"),
    ("offline_baseline", True, "revision"),
])
def test_operational_reference_answers_require_a_new_output_rule(role, grounded, severity):
    ref, use = "run:T1", "run:T2"
    reference_quote = "The service copies the reference answers."
    use_quote = "The service issues results for new requests."
    response = {"sound": [], "defects": [{
        "criterion": "technical", "reason": "The output path uses reference answers.",
        "synopsis_evidence": [ref], "anchor_type": "quotation", "anchor": reference_quote,
        "consequence": "New results cannot be emitted.", "repair": "Replace the output rule.",
        "core_commitment": "Issue results.", "core_effect": "The goal is retained.",
        "central_evidence": ref, "repair_impact": "adjust_existing_design",
        "reference_answer_use": {
            "role": role, "reference_quote": reference_quote, "reference_evidence": ref,
            "use_quote": use_quote if grounded else "Fabricated wording.", "use_evidence": use,
        },
    }]}
    rows = final_judgments("run", list(challenge_judgments(response)),
                           {ref: reference_quote, use: use_quote}, {ref, use}, set())
    finding = next(row for row in resolve_judgments(rows, rows, {"technical"}, require_repair=True)
                   if row["criterion"] == "technical")
    assert finding["assessment"] == severity


def test_scan_is_confirmed_on_its_original_page_and_can_ground_a_defect(tmp_path):
    raw = (Path(__file__).parents[1] / "benchmarks" / "validation" / "unseen-01.pdf").read_bytes()
    assert not any(page.strip() for page in pdf_text_index(raw).values())
    store = Store(Settings(tmp_path, {}))
    run = store.submit("scan", "scan.pdf", raw, "pdf", "")
    job = Evaluation(store, run, Transport())
    document_sha = hashlib.sha256(raw).hexdigest()
    atomic(tmp_path / "evaluations" / run / "synopsis.pdf", raw)
    job.save("proposal", {"manifest": [{"page": 1, "document_sha256": document_sha}]})
    ref = f"{run}:V1"
    locators = [dict(id=ref, medium="pdf", locator=1, access="visual_observation",
                     text="The closure check follows departure.", passage="")]

    class Model:
        def reason(self, evaluation, operation, schema, task, records, image):
            assert evaluation == run and operation.endswith(":1") and image.startswith(b"\x89PNG")
            return {"confirmed": [ref, "foreign:V2"], "transcription": {ref: "Diagram labels"}, "uncertainties": []}

    job.models = Model()
    proof, unconfirmed = job.review_visuals(locators, {ref})
    assert not unconfirmed
    assert proof["records"][0]["grounding"] == "visual_relation"
    assert not proof["records"][0]["transcription"]
    assert proof["records"][0]["document_sha256"] == document_sha
    job.save("frozen_visual_grounding", proof)
    job.models = None
    assert job.review_visuals(locators, {ref}) == (proof, set())
    defect = dict(
        quotation=None, visual_evidence=ref, consequence="The warning arrives after departure.",
        repair_scope="replace_core", repair="Move the closure decision before clearance.",
        core_commitment="Warn before departure.", core_effect="Replaces the central gate ordering.", core_survives=False,
        central_evidence=ref,
    )
    row = dict(criterion="technical", viable=False, defect=defect, reason="Late closure check.",
               synopsis_evidence=[ref], evidence=[], assumptions=[])
    for visual_ids, basis, expected in (
        ({ref}, "observed", "substantial_defect"),
        (set(), "observed", "uncertain"),
        ({ref}, "omission", "uncertain"),
    ):
        row["defect"]["basis"] = basis
        validated = final_judgments(run, [row], {ref: ""}, {ref}, set(), visuals=visual_ids, complete_coverage=False)
        resolved = resolve_judgments(validated, validated, {"technical"}, require_repair=True)
        assert next(item for item in resolved if item["criterion"] == "technical")["assessment"] == expected


def test_model_reuse_binds_exact_prompt_and_evidence_before_network(tmp_path):
    settings = Settings(tmp_path, {"OPENROUTER_API_KEY": "synthetic"})
    store = Store(settings)
    run = store.submit("cache", "input.txt", b"project", "txt", "")
    assert store.claim() == run
    paths = []

    def respond(req):
        paths.append(req.url.path)
        if req.url.path.endswith("/key"):
            return httpx.Response(200, json={"data": {"limit": 1, "limit_remaining": 1, "limit_reset": None}})
        return httpx.Response(200, json={
            "choices": [{"message": {"content": '{"label":"result"}'}, "finish_reason": "stop"}],
            "usage": {"cost": 0.001, "total_tokens": 40},
        })

    transport = Transport(httpx.Client(transport=httpx.MockTransport(respond)))
    model = Models(store, transport)
    assert model.reason(run, "probe", Probe, "Interpret", {"span": "original"}, smoke=True)["label"] == "result"
    restarted = Models(Store(settings), transport)
    assert restarted.reason(run, "probe", Probe, "Interpret", {"span": "original"}, smoke=True)["label"] == "result"
    for prompt, span in [("Revised prompt", "original"), ("Interpret", "revised span")]:
        with pytest.raises(Blocked, match="saved revision"):
            restarted.reason(run, "probe", Probe, prompt, {"span": span}, smoke=True)
    assert len(paths) == 1
    provenance = store.result(run, "request:probe")
    assert len(provenance["payload_sha256"]) == 64 and "original" not in json.dumps(provenance)


@pytest.mark.parametrize("fixture", ["dropped_citation", "repair_scope"])
def test_historical_assessment_replay(fixture):
    recording = json.loads((Path(__file__).with_name("replay") / f"{fixture}.json").read_text())
    citations = recording["citations"]
    assert fingerprint(citations) == recording["citation_sha256"]
    passages = {
        row["id"]: " ".join(row["passage"].split()) for row in citations
        if row["access"] == "verified_passage" and row["id"].startswith(("replay:T", "replay:S"))
    }
    visible = {row["id"] for row in citations}
    raw = recording["stages"]
    first, later = [
        final_judgments("replay", raw[operation], passages, visible, set(recording["works"]))
        for operation in ("model:verify:v4", "model:confirm-defects:v2")
    ]
    challenged = {row["criterion"] for row in raw["model:confirm-defects:v2"]}
    result = resolve_judgments(first, later, challenged, require_repair=fixture == "repair_scope")
    ratings = {row["criterion"]: row for row in result}
    if fixture == "dropped_citation":
        assert all(ratings[key]["assessment"] == "sound" for key in ("problem", "contribution"))
        assert ratings["evaluation"]["assessment"] == "revision"
    else:
        assert any(row.get("unresolved_scope") for row in result)
        assert not any(row["assessment"] == "substantial_defect" for row in result)
    assert any("string_too_long" in entry["codes"] for entry in recording["diagnostics"])


def test_frozen_submission_reuses_evidence_in_an_explicit_new_evaluation(tmp_path):
    store = Store(Settings(tmp_path, {}))
    run = store.submit("fixture", "original.txt", b"original plan", "txt", "")
    assert store.claim() == run
    work = {"id": f"{run}:W1"}
    records = {
        "proposal": {"manifest": [{"lines": 1}], "evidence": [{"id": f"{run}:S1"}]},
        "works:0": {"selected": [work], "found": 1},
        "analysis:0": {"comparisons": [{"work": work["id"]}]},
        "counter_attempts": [{"purpose": f"counter:{run}:R1"}],
        "verified": {"round": 0},
        "report": {"evidence": [{"id": f"{run}:W1:E1", "passage": "Saved passage.", "work": work["id"]}]},
    }
    for name, value in records.items():
        store.save(run, name, value)
    store.finish(run, "completed")
    first = submit_frozen_assessment(store, run, "frozen-one")
    second = submit_frozen_assessment(store, run, "frozen-two")
    assert len({run, first, second}) == 3
    assert store.result(first, "frozen_assessment") == store.result(second, "frozen_assessment")
    remapped = store.result(first, "frozen_evidence")[0]
    assert remapped == {"id": f"{first}:W1:E1", "work": f"{first}:W1", "passage": "Saved passage."}
    assert store.result(first, "counter_attempts")[0]["purpose"] == f"counter:{first}:R1"
    assert store.result(run, "report") == records["report"]


def test_changing_only_repair_scope_cannot_increase_verdict_severity():
    row = {
        "criterion": "technical", "assertion": "run:rubric:technical", "assessment": "uncertain",
        "reason": "The current evaluation biases the outcome.", "evidence": ["run:T1"], "assumptions": [],
    }
    defect = {
        "repair": "Freeze the settings on a separate sample.", "core_commitment": "Compare both algorithms.",
        "core_effect": "The algorithms and their proposed comparison remain intact.",
        "core_survives": True, "central_evidence": "run:T1", "consequence": "Scores are biased.",
        "repair_scope": "within_design",
    }
    def resolve(scope):
        challenged = {**row, "pending_defect": {**defect, "repair_scope": scope}}
        return resolve_judgments([row], [challenged], {"technical"}, require_repair=True)[0]

    assert resolve("within_design")["assessment"] == "revision"
    uncertain = resolve("replace_core")
    assert uncertain["assessment"] == "uncertain" and uncertain["unresolved_scope"]


@pytest.mark.parametrize("changed_version", [False, True])
def test_optional_second_comparison_preserves_first_when_assessment_capacity_is_reserved(tmp_path, changed_version):
    store = Store(Settings(tmp_path, {}))
    run = store.submit("refine", "input.txt", b"project", "txt", "")
    job = Evaluation(store, run, Transport())
    original = dict(id="run:W1", keys=["doi:first"], text="Original method",
                    title="First", kind="paper", url="https://example.com/one", year=2020)
    additional = {**original, "id": "run:W2", "keys": ["doi:second"], "title": "Second"}
    if changed_version:
        additional = {**original, "url": "https://example.com/new-version"}
    job.save("works:0", {"selected": [original], "found": 1})
    job.save("works:1", {"selected": [additional], "found": 2})
    job.save("proposal", {"evidence": [], "content": {"unknowns": []}})
    job.save("analysis:0", {"comparisons": [{"work": original["id"]}], "follow_up": [{"terms": "method"}]})

    class Model:
        def reason(self, *args, **kwargs):
            raise Blocked("The remaining model budget is reserved for assessment and verification.")

    job.models = Model()
    job.compare({"round": 1})
    assert job.get("analysis:1") == {"comparisons": [{"work": original["id"]}], "follow_up": []}
    assert job.selected(1) == [original]
    assert job.get("refinement_limit")


def test_supported_strength_does_not_erase_a_grounded_defect_in_the_same_criterion():
    ref = "run:T1"
    quote = "Select settings by maximizing the score on the held-out examples."
    response = {
        "sound": [{"criterion": "technical", "reason": "Both algorithms are implementable.", "synopsis_evidence": [ref]}],
        "defects": [{
            "criterion": "technical", "reason": "The estimates reuse the tuning data.", "synopsis_evidence": [ref],
            "anchor_type": "quotation", "anchor": quote, "basis": "observed", "consequence": "Biased comparison.",
            "repair": "Use a separate tuning split.", "core_commitment": "Compare the algorithms.",
            "core_effect": "Both algorithms still run.", "central_evidence": ref, "core_survives": True,
        }],
    }
    for expected, rows in (
        ("revision", response["defects"]),
        ("uncertain", response["defects"] * 2),
        ("uncertain", [{**response["defects"][0], "anchor": "Unsupported quotation."}]),
    ):
        judgments = final_judgments("run", list(challenge_judgments({**response, "defects": rows})),
                                   {ref: quote}, {ref}, set())
        resolved = resolve_judgments(judgments, judgments, {"technical"}, require_repair=True)
        assert next(row for row in resolved if row["criterion"] == "technical")["assessment"] == expected


def test_multiple_grounded_defects_are_resolved_and_preserved_per_criterion():
    ref, chunk, other = "run:T1", "run:T1.2", "run:T2"
    observed = "The selection and scoring datasets are identical."
    commitment = "The detector will read the actual incident boundaries."
    primary = {
        "criterion": "technical", "reason": "The scoring data is reused for selection.",
        "synopsis_evidence": [ref], "anchor_type": "quotation", "anchor": observed,
        "consequence": "The scores are biased.", "repair": "Separate the datasets.",
        "central_evidence": ref, "core_commitment": "Compare the detectors.",
        "core_effect": "The same detectors are compared.", "core_survives": True,
    }
    secondary = {
        **primary, "reason": "The inference path requires evaluation labels.",
        "synopsis_evidence": [other], "anchor": commitment, "central_evidence": other,
        "consequence": "The detector cannot operate on new cases.", "repair": "Replace label lookup.",
        "core_commitment": "Use actual incident boundaries.", "core_effect": "Replace the inference method.",
        "core_survives": False,
    }
    rows = list(challenge_judgments({"sound": [], "defects": [primary, secondary]}))
    passages = {ref: "Calibration and evaluation are described below.", chunk: observed, other: commitment}
    judged = final_judgments("run", rows, passages, set(passages), set())
    result = resolve_judgments(judged, judged, {"technical"}, require_repair=True)
    finding = next(item for item in result if item["criterion"] == "technical")
    first, = finding["additional_defects"]
    assert finding["assessment"] == "substantial_defect" and finding["evidence"] == [other]
    assert first["assessment"] == "revision" and first["evidence"] == [ref, chunk]
    assert finding["concern"] != first["concern"]
    passages["run:T3"] = observed
    judged = final_judgments("run", rows, passages, set(passages), set())
    result = resolve_judgments(judged, judged, {"technical"}, require_repair=True)
    assert not next(item for item in result if item["criterion"] == "technical").get("additional_defects")


def test_unanswered_defect_challenge_keeps_observation_and_citation_without_a_rating():
    reference = "run:V1"
    anchor = {"criterion": "technical", "reason": "The check occurs after departure.",
              "anchor_type": "visual", "anchor": reference, "synopsis_evidence": [reference],
              "consequence": "The warning arrives too late."}
    prior = final_judgments(
        "run", list(challenge_judgments({"sound": [], "defects": [anchor]})),
        {}, {reference}, set(), visuals={reference}, complete_coverage=False,
    )
    later = final_judgments("run", [], {}, {reference}, set(), visuals={reference}, complete_coverage=False)
    resolved = resolve_judgments(prior, later, {"technical"}, require_repair=True)
    finding = next(item for item in resolved if item["criterion"] == "technical")
    assert finding["assessment"] == "uncertain" and finding["evidence"] == [reference]
    assert "occurs after departure" in finding["reason"] and "did not resolve" in finding["reason"]
    assert not finding.get("repair_argument")


def test_rubric_accepts_a_complete_explanation_within_a_bounded_field():
    explanation = "A documented assumption needs to be checked before deployment. " * 5
    row = {"status": "sound", "reason": explanation, "synopsis_evidence": ["T1"]}
    assert RubricCriterion.model_validate(row).reason == explanation
    with pytest.raises(ValidationError, match="at most 2400 characters"):
        RubricCriterion.model_validate({**row, "reason": explanation * 10})


@pytest.mark.parametrize(("provided", "expected"), [(True, "revision"), (False, "uncertain")])
def test_repair_commitment_reference_is_validated_separately_from_defect_anchor(provided, expected):
    ref, central = "run:T1", "run:T2"
    quote = "Select and score the settings on the same examples."
    response = {"sound": [], "defects": [{
        "criterion": "technical", "reason": "The score uses the tuning data.", "synopsis_evidence": [ref],
        "anchor_type": "quotation", "anchor": quote, "basis": "observed", "consequence": "Biased estimate.",
        "repair": "Make a separate tuning split.", "core_commitment": "Compare the algorithms.",
        "core_effect": "The same algorithms are compared.", "central_evidence": "T2", "core_survives": True,
    }]}
    passages = {ref: quote}
    if provided:
        passages[central] = "Our goal is to compare these algorithms."
    judgments = final_judgments("run", list(challenge_judgments(response)), passages, {ref, central}, set())
    resolved = resolve_judgments(judgments, judgments, {"technical"}, require_repair=True)
    finding = next(row for row in resolved if row["criterion"] == "technical")
    assert finding["assessment"] == expected
    assert (central in finding["evidence"]) is provided


@pytest.mark.parametrize(("relationship", "supported", "expected"), [
    ("documented_difference", True, "potentially_original"),
    ("overlap", True, "adaptation"),
    ("documented_difference", False, "unresolved"),
])
def test_counter_search_uses_supported_feature_relationship(relationship, supported, expected):
    cid = "run:R1"
    source = dict(id="run:W1", keys=["work-identity"])
    relation = dict(work=source["id"], relationship=relationship, assertion=f"{cid}:prior:1")
    review = {"candidates": [{"candidate": cid, "status": "potentially_original",
                              "prior_art": [relation], "related": []}]}
    assertions = [dict(id=id_, type="recommendation", text="Claim", evidence=[]) for id_ in (cid, relation["assertion"])]
    searches = [
        dict(id=term, purpose=f"counter:{cid}", terms=term, source="crossref", status="success", works=[source])
        for term in ("a", "b")
    ]
    verified = {"judgments": [], "findings": [
        {"assertion": cid, "status": "supported", "reason": "checked"},
        {"assertion": relation["assertion"], "status": "supported" if supported else "uncertain", "reason": "checked"},
    ]}
    recommendations, _ = adjudicate(
        "run", {"comparisons": [], "candidates": [{"change": "Test proposal"}]},
        review, verified, searches, [source], assertions,
    )
    assert recommendations[0]["status"] == expected
