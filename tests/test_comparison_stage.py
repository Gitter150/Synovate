from synovate.assessment import ground_analysis


def test_comparisons_use_only_the_selected_work_passages_in_the_packet():
    proposal = [{"id": "claim"}]
    works = [{"id": "repo"}, {"id": "paper"}]
    packet = [{"id": "file", "work": "repo", "access": "code_inspected"},
              {"id": "abstract", "work": "paper", "access": "abstract_only"}]
    row = {"work": "repo", "claim": "claim", "relationship": "supported_difference", "reason": "Original reason"}
    result = ground_analysis({"comparisons": [
        {**row, "evidence": ["not-supplied", "abstract", "file", "file"]},
        {**row, "evidence": ["abstract"]},
        {**row, "work": "paper", "evidence": ["abstract"]},
    ], "candidates": [], "follow_up": [], "gaps": ["Uncited conclusion"]}, proposal, works, packet)
    assert result["comparisons"][0]["evidence"] == ["file"]
    assert result["comparisons"][0]["relationship"] == "supported_difference"
    assert result["comparisons"][1]["evidence"] == []
    assert [row["relationship"] for row in result["comparisons"][1:]] == ["unknown", "unknown"]
    assert result["gaps"] == []


def test_only_proposal_grounded_ideas_with_distinct_public_queries_reach_counter_search():
    proposal = [{"id": "claim"}]
    packet = [{"id": "source", "work": "paper", "access": "abstract_only"}]
    a = {"source": "crossref", "terms": "calibration leakage"}
    b = {"source": "github", "terms": "threshold selection"}
    ideas = [
        {"evidence": ["source"], "queries": [a, b]},
        {"evidence": ["claim", "source"], "queries": [a, {**b, "terms": a["terms"]}]},
        {"evidence": ["claim", "source"], "queries": [a, b]},
    ]
    result = ground_analysis({"comparisons": [], "candidates": ideas,
                              "follow_up": [{"source": "github", "terms": "secret@example.com"}]},
                             proposal, [{"id": "paper"}], packet)
    assert result["candidates"] == ideas[-1:]
    assert result["follow_up"] == []


def test_partial_compare_failure_preserves_unresolved_work_and_retries_on_refinement(tmp_path):
    from synovate.config import Blocked, Settings
    from synovate.domain import Analysis
    from synovate.research import paper
    from synovate.storage import Store
    from synovate.workflow import COMPARE_TASK, Evaluation

    assert "confirmed visual observation ID" in COMPARE_TASK
    assert "If neither quoted text nor a confirmed visual ID is available" in COMPARE_TASK

    store = Store(Settings(tmp_path, {}))
    run = store.submit("comp-fail", "proposal.txt", b"Trailing median anomaly detection.", "txt", "")
    assert store.claim() == run
    job = Evaluation(store, run, None)
    claim = {"id": f"{run}:S1", "kind": "contribution", "text": "Trailing median scorer",
             "passage": "Trailing median anomaly detection.", "locator": 1, "medium": "text", "access": "verified_passage"}
    w1 = {**paper("Peer One", identifier="w1", pdf="https://example.org/1.pdf", text="Median scoring"),
          "id": f"{run}:W1", "provenance": [], "comparison_selected": True, "reading": {
              "url": "https://example.org/1.pdf", "sha256": "sha1", "page_count": 1,
              "pages": [{"page": 1, "status": "oriented"}],
              "observations": [{"page": 1, "section": "Method", "description": "Median scoring method",
                                "quotation": "Median scoring method", "visual": False, "grounding": "exact_text",
                                "text_sha256": "t1", "unknowns": []}],
          }}
    w2 = {**paper("Closer Failed", identifier="w2", pdf="https://example.org/2.pdf", text="Trailing median"),
          "id": f"{run}:W2", "provenance": [], "comparison_selected": True, "reading": {
              "url": "https://example.org/2.pdf", "sha256": "sha2", "page_count": 1,
              "pages": [{"page": 1, "status": "oriented"}],
              "observations": [{"page": 1, "section": "Method", "description": "Trailing median deviation",
                                "quotation": "Trailing median deviation", "visual": False, "grounding": "exact_text",
                                "text_sha256": "t2", "unknowns": []}],
          }}
    job.save("proposal", {"evidence": [claim], "content": {"title": "P", "summary": "S", "unknowns": []}})
    job.save("synopsis_context", [claim])
    job.save("screening:0", [{"work": w2["id"], "claims": [claim["id"]], "reason": "Closer match"}])
    job.save("works:0", {"selected": [w1, w2], "found": 2})

    seen_ops = []

    class Model:
        def reason(self, evaluation, operation, schema, task, records):
            seen_ops.append((operation, records["works"][0]["id"]))
            wid = records["works"][0]["id"]
            if schema is Analysis and operation.startswith("model:compare:v5:0:") and wid == w2["id"]:
                raise Blocked("output limit reached", code="output_limit")
            ev = records["evidence"][0]
            return {
                "comparisons": [{
                    "claim": claim["id"], "work": wid, "relationship": "partial_overlap",
                    "reason": "Shares median window.", "evidence": [ev["id"]], "uncertainty": [],
                    "shared_feature": {
                        "feature": "Median scoring",
                        "synopsis_evidence": claim["id"], "synopsis_quote": "Trailing median",
                        "source_evidence": ev["id"],
                        "source_quote": "Median scoring method" if wid == w1["id"] else "Trailing median deviation",
                    },
                    "documented_contrast": None,
                }],
                "candidates": [], "gaps": [], "follow_up": [], "reading_requests": [],
            }

    job.models = Model()
    job.compare({"round": 0})
    a0 = job.get("analysis:0")
    by_work = {row["work"]: row for row in a0["comparisons"]}
    assert by_work[w1["id"]]["relationship"] == "partial_overlap"
    assert by_work[w2["id"]]["relationship"] == "unknown"
    assert "interrupted" in by_work[w2["id"]]["reason"].lower()
    assert job.get(f"compare_limit:0:{w2['id']}")["work"] == w2["id"]
    report = job.assemble()
    assert any("Closer Failed" in item for item in report["limitations"])

    # Round 1 must NOT skip w2 via unchanged even though its evidence did not change.
    job.save("works:1", {"selected": [w1, w2], "found": 2})
    job.compare({"round": 1})
    a1 = job.get("analysis:1")
    assert {row["work"]: row["relationship"] for row in a1["comparisons"]} == {
        w1["id"]: "partial_overlap",
        w2["id"]: "partial_overlap",
    }
    assert not any(wid == w1["id"] and ":1:" in op for op, wid in seen_ops)
    assert any(wid == w2["id"] and ":1:" in op for op, wid in seen_ops)


def test_unattributed_compare_failure_and_prior_art_evidence_ownership(tmp_path):
    from synovate.assessment import RUBRIC, apply_comparison_checks, checks
    from synovate.config import Blocked, Settings
    from synovate.domain import Analysis, AssertionVerification, MaterialChallenge, PanelAssessment
    from synovate.research import paper
    from synovate.storage import Store
    from synovate.workflow import Evaluation, scoped_verification_inputs

    store = Store(Settings(tmp_path, {}))
    run = store.submit("unattrib", "proposal.txt", b"Claim one and claim two.", "txt", "")
    assert store.claim() == run
    job = Evaluation(store, run, None)
    c1 = {"id": f"{run}:S1", "kind": "contribution", "text": "Claim one",
          "passage": "Claim one.", "locator": 1, "medium": "text", "access": "verified_passage"}
    c2 = {"id": f"{run}:S2", "kind": "contribution", "text": "Claim two",
          "passage": "Claim two.", "locator": 1, "medium": "text", "access": "verified_passage"}
    w1 = {**paper("Paper One", identifier="p1", pdf="https://example.org/1.pdf", text="P1"),
          "id": f"{run}:W1", "provenance": [], "comparison_selected": True, "reading": {
              "url": "https://example.org/1.pdf", "sha256": "s1", "page_count": 1,
              "pages": [{"page": 1, "status": "oriented"}],
              "observations": [{"page": 1, "section": "M", "description": "Match", "quotation": "Match",
                                "visual": False, "grounding": "exact_text", "text_sha256": "t1", "unknowns": []}],
          }}
    w2 = {**paper("Paper Two", identifier="p2", pdf="https://example.org/2.pdf", text="P2"),
          "id": f"{run}:W2", "provenance": [], "comparison_selected": True, "reading": {
              "url": "https://example.org/2.pdf", "sha256": "s2", "page_count": 1,
              "pages": [{"page": 1, "status": "oriented"}],
              "observations": [{"page": 1, "section": "M", "description": "Match two", "quotation": "Match two",
                                "visual": False, "grounding": "exact_text", "text_sha256": "t2", "unknowns": []}],
          }}
    job.save("proposal", {"evidence": [c1, c2], "content": {"title": "P", "summary": "S", "unknowns": []}})
    job.save("synopsis_context", [c1, c2])
    # Deliberately omit screening:0 map!
    job.save("works:0", {"selected": [w1, w2], "found": 2})

    assessment_inputs = []

    class Model:
        def reason(self, evaluation, operation, schema, task, records):
            if schema is Analysis:
                wid = records["works"][0]["id"]
                if operation.startswith("model:compare:v5:0:") and wid == w2["id"]:
                    raise Blocked("output limit reached", code="output_limit")
                ev = records["evidence"][0]
                return {"comparisons": [
                    {"claim": c1["id"], "work": wid, "relationship": "partial_overlap",
                     "reason": "Overlap one.", "evidence": [ev["id"]], "uncertainty": [],
                     "shared_feature": {"feature": "F1", "synopsis_evidence": c1["id"], "synopsis_quote": "Claim one",
                                        "source_evidence": ev["id"], "source_quote": ev["passage"]},
                     "documented_contrast": None},
                    {"claim": c2["id"], "work": wid, "relationship": "partial_overlap",
                     "reason": "Overlap two.", "evidence": [ev["id"]], "uncertainty": [],
                     "shared_feature": {"feature": "F2", "synopsis_evidence": c2["id"], "synopsis_quote": "Claim two",
                                        "source_evidence": ev["id"], "source_quote": ev["passage"]},
                     "documented_contrast": None},
                ], "candidates": [], "gaps": [], "follow_up": [], "reading_requests": []}
            if schema is AssertionVerification:
                return {"findings": [
                    {"assertion": a["id"], "status": "supported", "reason": "Verified."}
                    for a in records["assertions"]
                ], "qualified_inferences": []}
            if schema is PanelAssessment:
                assessment_inputs.append(records)
                return {
                    "judgments": {k: {"status": "sound", "reason": "Sound.", "synopsis_evidence": [c1["id"]]}
                                  for k in RUBRIC["criteria"]},
                    "originality": "Scientific originality.", "engineering": "Engineering.",
                    "education": "Education.", "candidates": [], "unresolved": [],
                    "contribution_basis": "scientific",
                    "material_comparisons": [c["assertion"] for c in records["comparisons"]],
                }
            if schema is MaterialChallenge:
                return {"findings": []}
            raise AssertionError(schema)

    job.models = Model()
    job.compare({"round": 0})
    a0 = job.get("analysis:0")
    # w2 must NOT fabricate an arbitrary material_ids[:1] claim row; interruption stays work-level
    assert all(row["work"] == w1["id"] for row in a0["comparisons"])
    lim = job.get(f"compare_limit:0:{w2['id']}")
    assert lim["attribution"] == "work_only" and lim["claims"] == []

    job.assess({"round": 0})
    assert assessment_inputs[-1]["interrupted_comparisons"][0]["work"] == w2["id"]
    job.verify({"round": 0})
    verified0 = job.get("verified")
    # Unattributed interruption must prevent contribution criterion from being finalized as sound
    contrib0 = next(j for j in verified0["review"]["judgments"] if j["criterion"] == "contribution")
    assert contrib0["assessment"] == "uncertain"
    rep0 = job.assemble(verified0)
    assert any("affected claims unattributed" in item and "Paper Two" in item for item in rep0["limitations"])
    assert rep0["interrupted_comparisons"] == [lim]

    # Recover w2 in Round 1 on a fresh evaluation from Round 0 state and verify obsolete limitation clears
    run_rec = store.submit("unattrib-rec", "proposal.txt", b"Claim one and claim two.", "txt", "")
    store.finish(run, "completed")
    assert store.claim() == run_rec
    job_rec = Evaluation(store, run_rec, None)
    rc1 = {**c1, "id": f"{run_rec}:S1"}
    rc2 = {**c2, "id": f"{run_rec}:S2"}
    rw1 = {**w1, "id": f"{run_rec}:W1"}
    rw2 = {**w2, "id": f"{run_rec}:W2"}

    class ModelRec:
        def reason(self, evaluation, operation, schema, task, records):
            if schema is Analysis:
                wid = records["works"][0]["id"]
                if operation.startswith("model:compare:v5:0:") and wid == rw2["id"]:
                    raise Blocked("output limit reached", code="output_limit")
                ev = records["evidence"][0]
                return {"comparisons": [
                    {"claim": rc1["id"], "work": wid, "relationship": "partial_overlap",
                     "reason": "Overlap one.", "evidence": [ev["id"]], "uncertainty": [],
                     "shared_feature": {"feature": "F1", "synopsis_evidence": rc1["id"], "synopsis_quote": "Claim one",
                                        "source_evidence": ev["id"], "source_quote": ev["passage"]},
                     "documented_contrast": None},
                    {"claim": rc2["id"], "work": wid, "relationship": "partial_overlap",
                     "reason": "Overlap two.", "evidence": [ev["id"]], "uncertainty": [],
                     "shared_feature": {"feature": "F2", "synopsis_evidence": rc2["id"], "synopsis_quote": "Claim two",
                                        "source_evidence": ev["id"], "source_quote": ev["passage"]},
                     "documented_contrast": None},
                ], "candidates": [], "gaps": [], "follow_up": [], "reading_requests": []}
            if schema is AssertionVerification:
                return {"findings": [
                    {"assertion": a["id"], "status": "supported", "reason": "Verified."}
                    for a in records["assertions"]
                ], "qualified_inferences": []}
            if schema is PanelAssessment:
                assessment_inputs.append(records)
                return {
                    "judgments": {k: {"status": "sound", "reason": "Sound.", "synopsis_evidence": [rc1["id"]]}
                                  for k in RUBRIC["criteria"]},
                    "originality": "Scientific originality.", "engineering": "Engineering.",
                    "education": "Education.", "candidates": [], "unresolved": [],
                    "contribution_basis": "scientific",
                    "material_comparisons": [c["assertion"] for c in records["comparisons"]],
                }
            if schema is MaterialChallenge:
                return {"findings": []}
            raise AssertionError(schema)

    job_rec.save("proposal", {"evidence": [rc1, rc2], "content": {"title": "P", "summary": "S", "unknowns": []}})
    job_rec.save("synopsis_context", [rc1, rc2])
    job_rec.save("works:0", {"selected": [rw1, rw2], "found": 2})
    job_rec.models = ModelRec()
    job_rec.compare({"round": 0})
    assert job_rec.get(f"compare_limit:0:{rw2['id']}")["attribution"] == "work_only"
    job_rec.save("works:1", {"selected": [rw1, rw2], "found": 2})
    job_rec.compare({"round": 1})
    assert job_rec.get(f"compare_limit:1:{rw2['id']}") is None
    job_rec.assess({"round": 1})
    assert assessment_inputs[-1]["interrupted_comparisons"] == []
    job_rec.verify({"round": 1})
    verified1 = job_rec.get("verified")
    contrib1 = next(j for j in verified1["review"]["judgments"] if j["criterion"] == "contribution")
    assert contrib1["assessment"] == "sound"
    rep1 = job_rec.assemble(verified1)
    assert not any("Interrupted comparison" in item for item in rep1["limitations"])
    assert rep1["interrupted_comparisons"] == []

    # Prior-art assertion without direct 'work' field must still keep owning work's coverage & exclude unrelated W2
    inputs = {
        "proposal": [{"id": "r:S1"}],
        "synopsis_text": [{"id": "r:T1", "passage": "Uses shadow checksum."}],
        "visual_review": {"records": []},
        "unconfirmed_proposal_ids": [],
        "evidence": [
            {"id": "r:W1:E1", "work": "r:W1", "access": "full_text", "passage": "Real cited passage", "unknowns": ["Qual 1"]},
            {"id": "r:W2:E9", "work": "r:W2", "access": "full_text", "passage": "Unrelated 200KB text " * 200},
        ],
        "source_coverage": {"r:W1": {"page_count": 5, "unresolved_questions": ["Check Fig 2"]},
                            "r:W2": {"page_count": 50}},
        "complete_synopsis_coverage": True,
    }
    prior_art = {"id": "r:R1:prior:1", "type": "prior_art", "text": "overlap", "evidence": ["r:S1", "r:W1:E1"]}
    scoped_pa = scoped_verification_inputs(inputs, [prior_art])
    assert list(scoped_pa["source_coverage"]) == ["r:W1"]
    assert scoped_pa["source_coverage"]["r:W1"]["unresolved_questions"] == ["Check Fig 2"]
    assert [e["id"] for e in scoped_pa["evidence"]] == ["r:W1:E1"]

    # Missing or mismatched proof IDs must NOT establish overlap
    missing_proof_comp = {
        "assertion": "r:C1", "relationship": "overlap", "reason": "Claims overlap",
        "evidence": ["r:W1:E1"],
        "shared_feature": {"feature": "Gate", "synopsis_evidence": "r:S1", "synopsis_quote": "shadow checksum",
                           "source_evidence": "r:W2:E9", "source_quote": "Real cited passage"},
        "documented_contrast": None,
    }
    draft = {"id": "r:C1", "claim": "r:S1", "work": "r:W1", "primary_evidence": ["r:W1:E1"], "evidence": ["r:S1", "r:W1:E1"]}
    analysis_bad = {"comparisons": [{**missing_proof_comp}]}
    support = apply_comparison_checks(
        analysis_bad, [draft], [missing_proof_comp],
        {"r:W1:E1": inputs["evidence"][0], "r:W2:E9": inputs["evidence"][1]},
        {"r:S1": "Uses shadow checksum."},
    )
    assert support[0]["status"] == "uncertain"
    assert analysis_bad["comparisons"][0]["relationship"] == "unknown"

    # Prior-art relation citing mismatched/missing work passage is stripped in checks()
    review_pa = {
        "judgments": [{"criterion": "contribution", "assertion": "r:rubric:contribution",
                       "assessment": "sound", "reason": "ok", "evidence": ["r:S1"], "assumptions": []}],
        "originality": "O", "engineering": "E", "education": "Ed",
        "candidates": [{"candidate": "r:R1", "status": "adaptation", "distinction": "d", "related": ["r:W1"],
                        "prior_art": [{"work": "r:W1", "relationship": "overlap", "feature": "F", "evidence": ["r:W2:E9"]}]}],
        "unresolved": [], "contribution_basis": "scientific",
    }
    cand_assertions = checks(
        {"comparisons": [], "candidates": [{"change": "X", "motivation": "M", "mechanism": "G", "baseline": "B",
                                            "experiment": "E", "evidence": ["r:S1"], "queries": []}]},
        review_pa, [{"id": "r:S1"}], inputs["evidence"], [{"id": "r:W1"}, {"id": "r:W2"}], "r",
    )
    assert not any(a["type"] == "prior_art" for a in cand_assertions)
    assert review_pa["candidates"][0]["prior_art"] == []


def test_scoped_verification_inputs_and_confirmed_visual_comparison():
    from synovate.assessment import apply_comparison_checks
    from synovate.workflow import scoped_verification_inputs

    inputs = {
        "proposal": [{"id": "r:S1"}],
        "synopsis_text": [{"id": "r:T1", "passage": "Uses trailing median thresholding."}],
        "visual_review": {"records": []},
        "unconfirmed_proposal_ids": [],
        "evidence": [
            {"id": "r:W1:E1", "work": "r:W1", "access": "visual_observation", "confirmed": True, "passage": "Fig 2 diagram"},
            {"id": "r:W2:E99", "work": "r:W2", "access": "full_text", "passage": "Unrelated 200KB text " * 200},
        ],
        "source_coverage": {"r:W1": {"page_count": 5}, "r:W2": {"page_count": 40}},
        "complete_synopsis_coverage": True,
    }
    assertion = {"id": "r:C1", "claim": "r:S1", "work": "r:W1", "primary_evidence": ["r:W1:E1"], "evidence": ["r:S1", "r:W1:E1"]}
    comparisons = [
        {"assertion": "r:C1", "work": "r:W1", "evidence": ["r:W1:E1"],
         "shared_feature": {"feature": "Visual overlap", "synopsis_evidence": "r:S1", "synopsis_quote": "trailing median",
                            "source_evidence": "r:W1:E1", "source_quote": ""},
         "documented_contrast": None},
        {"assertion": "r:C2", "work": "r:W2", "evidence": ["r:W2:E99"], "shared_feature": None, "documented_contrast": None},
    ]
    scoped = scoped_verification_inputs(inputs, [assertion], comparisons)
    assert [row["id"] for row in scoped["evidence"]] == ["r:W1:E1"]
    assert list(scoped["source_coverage"]) == ["r:W1"]
    assert [row["assertion"] for row in scoped["comparisons"]] == ["r:C1"]

    # Empty source_quote with confirmed visual_observation passes two-sided proof check.
    sources = {"r:W1:E1": inputs["evidence"][0]}
    analysis = {"comparisons": [{**comparisons[0], "relationship": "partial_overlap", "reason": "Visual overlap"}]}
    support = apply_comparison_checks(analysis, [assertion], [comparisons[0] | {"relationship": "partial_overlap", "reason": "Visual overlap"}],
                                      sources, {"r:S1": "Uses trailing median thresholding."})
    assert support[0]["status"] == "supported"
    assert analysis["comparisons"][0]["relationship"] == "partial_overlap"
