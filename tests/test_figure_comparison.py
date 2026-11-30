import json
from pathlib import Path

from synovate.assessment import RUBRIC
from synovate.config import Settings
from synovate.domain import (
    Analysis,
    AssertionVerification,
    CandidateProposals,
    MaterialChallenge,
    PanelAssessment,
    Plan,
    Proposal,
    ReadingShortlist,
    VisualCheck,
)
from synovate.reader import Reading
from synovate.storage import Store, atomic, digest
from synovate.workflow import Evaluation


def _load_fixture():
    path = Path("benchmarks/validation/figure-decisive-fixture.json")
    return json.loads(path.read_text(encoding="utf-8"))


def _run_figure_pipeline(tmp_path, pdf_path, confirm_visual, try_bad_claim=False):
    fixture = _load_fixture()
    synopsis_bytes = Path(fixture["synopsis_file"]).read_bytes()
    paper_bytes = Path(pdf_path).read_bytes()

    store = Store(Settings(tmp_path, {}))
    run = store.submit("figure-test", "figure-decisive-synopsis.txt", synopsis_bytes, "txt", "")
    assert store.claim() == run
    job = Evaluation(store, run, None)

    class PaperResearch:
        def search(self, evaluation, source, terms, purpose="discovery"):
            return {
                "id": f"search:{source}",
                "source": source,
                "terms": terms,
                "purpose": purpose,
                "status": "success",
                "works": [{
                    "title": "Buffered Ledger Storage for Low-Power Edge Nodes",
                    "url": "https://arxiv.org/abs/2402.00001",
                    "keys": ["arxiv:2402.00001"],
                    "doi": "",
                    "text": "Embedded edge ring buffer memory layout and flash energy measurements.",
                    "year": 2024,
                    "pdf": "https://arxiv.org/pdf/2402.00001",
                    "archive": "",
                    "scholar": "",
                    "version": "2402.00001",
                    "kind": "paper",
                }],
                "truncated": False,
            }

        def resolve_pdf(self, evaluation, work):
            return ["https://arxiv.org/pdf/2402.00001"]

        def fetch_pdf(self, evaluation, url, file):
            atomic(file, paper_bytes)
            return digest(paper_bytes)

        def find_supplement(self, evaluation, url):
            return ""

    trace = {
        "reading_modes": [],
        "direct_ops": [],
        "visual_checks": [],
        "compare_ops": [],
        "page2_text_has_gate": False,
    }

    class PipelineModels:
        def direct(self, evaluation, operation, schema, task, medium, content, **kwargs):
            if schema is Proposal:
                return {
                    "title": "Zero-Copy Telemetry Buffer Validator",
                    "summary": "Buffered flash telemetry pipeline with pre-commit checksum gate.",
                    "claims": [{
                        "locator": 8,
                        "text": "Every buffered telemetry segment passes a Shadow Checksum Gate before Immutable Commit.",
                        "passage": "every buffered telemetry segment must first pass a Shadow Checksum Gate before Immutable Commit executes to persistent storage.",
                        "kind": "contribution",
                        "origin": "explicit",
                    }],
                    "sections": [
                        {"title": "Problem & Scope", "locator": 3},
                        {"title": "Core Contribution", "locator": 6},
                    ],
                    "visuals": [],
                    "unknowns": [],
                }
            if schema is Reading:
                trace["direct_ops"].append((operation, medium))
                trace["reading_modes"].append(medium)
                if medium == "text":
                    trace["page2_text_has_gate"] = "Shadow Checksum Gate" in content
                    return {
                        "observations": [{
                            "page": 2,
                            "section": "3. Write Pipeline Architecture",
                            "description": "Prose omits internal pipeline stage names and refers to Figure 1.",
                            "quotation": "exact internal stage names and ordering are not repeated in text and are presented exclusively in Figure 1 below",
                            "visual": False,
                            "unknowns": ["Stage ordering inside Figure 1 is not stated in prose."],
                        }],
                        "follow_pages": [2],
                        "unresolved_questions": ["What pipeline stages appear in Figure 1 on page 2?"],
                    }
                assert medium == "pdf"
                if confirm_visual:
                    desc = "Figure 1 shows Ring Buffer -> Shadow Checksum Gate -> Immutable Commit."
                else:
                    desc = "Figure 1 shows Ring Buffer -> Stage Redacted -> Storage Block with gate sequence omitted."
                return {
                    "observations": [{
                        "page": 2,
                        "section": "3. Write Pipeline Architecture",
                        "description": desc,
                        "quotation": "",
                        "visual": True,
                        "unknowns": [] if confirm_visual else ["Middle gate stage is redacted."],
                    }],
                    "follow_pages": [],
                    "unresolved_questions": [] if confirm_visual else ["Redacted stage prevents identifying gate sequence."],
                }
            raise AssertionError(f"Unexpected direct schema: {schema}")

        def reason(self, evaluation, operation, schema, task, records, images=None, image=None):
            if schema is Plan:
                return {"queries": [{"source": "arxiv", "terms": "edge telemetry buffer commit pipeline", "purpose": "overview"}]}
            if schema is ReadingShortlist:
                return {"selected": [{"work": records["works"][0]["id"], "claims": [records["proposal"][0]["id"]], "reason": "Closest architecture"}]}
            if schema is VisualCheck:
                imgs = images or ([image] if image is not None else [])
                assert imgs and imgs[0].startswith(b"\x89PNG")
                trace["visual_checks"].append({"operation": operation, "images": len(imgs), "records": records})
                if confirm_visual:
                    return {"confirmed": ["0"], "transcription": {}, "uncertainties": []}
                return {"confirmed": [], "transcription": {}, "uncertainties": ["Figure gate name is redacted or unconfirmed."]}
            if schema is Analysis:
                trace["compare_ops"].append(operation)
                claim = records["proposal"][0]
                wid = records["works"][0]["id"]
                focused = "compare-focused" in operation
                visual_ev = [e for e in records["evidence"] if e["access"] == "visual_observation" and e.get("confirmed")]
                unconf_ev = [e for e in records["evidence"] if e["access"] == "unverified_observation"]
                if not focused:
                    return {
                        "comparisons": [{"claim": claim["id"], "work": wid, "relationship": "unknown",
                                         "reason": "Prose references Figure 1 on page 2 without naming stages.",
                                         "evidence": [records["evidence"][0]["id"]], "uncertainty": ["Inspect Figure 1."],
                                         "shared_feature": None, "documented_contrast": None}],
                        "candidates": [], "gaps": [], "follow_up": [],
                        "reading_requests": [{"claim": claim["id"], "document": "paper", "page": 2,
                                              "question": "Inspect Figure 1 on page 2 for the write pipeline stage order."}],
                    }
                if visual_ev:
                    ev_id = visual_ev[0]["id"]
                    return {
                        "comparisons": [{"claim": claim["id"], "work": wid, "relationship": "partial_overlap",
                                         "reason": "Figure 1 on page 2 shows Shadow Checksum Gate before Immutable Commit.",
                                         "evidence": [ev_id], "uncertainty": [],
                                         "shared_feature": {
                                             "feature": "Shadow Checksum Gate precedes Immutable Commit",
                                             "synopsis_evidence": claim["id"],
                                             "synopsis_quote": "pass a Shadow Checksum Gate before Immutable Commit",
                                             "source_evidence": ev_id,
                                             "source_quote": "",
                                         },
                                         "documented_contrast": None}],
                        "candidates": [], "gaps": [], "follow_up": [], "reading_requests": [],
                    }
                if try_bad_claim and unconf_ev:
                    ev_id = unconf_ev[0]["id"]
                    return {
                        "comparisons": [{"claim": claim["id"], "work": wid, "relationship": "partial_overlap",
                                         "reason": "Attempted overlap using unconfirmed figure.",
                                         "evidence": [ev_id], "uncertainty": [],
                                         "shared_feature": {
                                             "feature": "Unconfirmed gate",
                                             "synopsis_evidence": claim["id"],
                                             "synopsis_quote": "Shadow Checksum Gate",
                                             "source_evidence": ev_id,
                                             "source_quote": "",
                                         },
                                         "documented_contrast": None}],
                        "candidates": [], "gaps": [], "follow_up": [], "reading_requests": [],
                    }
                return {
                    "comparisons": [{"claim": claim["id"], "work": wid, "relationship": "unknown",
                                     "reason": "Figure 1 remains unresolved.", "evidence": [], "uncertainty": ["Redacted."],
                                     "shared_feature": None, "documented_contrast": None}],
                    "candidates": [], "gaps": [], "follow_up": [], "reading_requests": [],
                }
            if schema is CandidateProposals:
                return {"candidates": []}
            if schema is AssertionVerification:
                return {"findings": [
                    {"assertion": a["id"], "status": "supported", "reason": "Confirmed against Figure 1."}
                    for a in records["assertions"]
                ], "qualified_inferences": []}
            if schema is PanelAssessment:
                return {
                    "judgments": {k: {"status": "sound", "reason": "Sound.", "synopsis_evidence": [records["proposal"][0]["id"]]}
                                  for k in RUBRIC["criteria"]},
                    "originality": "Educational replication.", "engineering": "Sound engineering.",
                    "education": "Good pedagogical structure.", "candidates": [], "unresolved": [],
                    "contribution_basis": "educational",
                    "material_comparisons": [c["assertion"] for c in records["comparisons"]],
                }
            if schema is MaterialChallenge:
                return {"findings": []}
            raise AssertionError(f"Unexpected reason schema: {schema}")

    job.research = PaperResearch()
    job.models = PipelineModels()

    state = {"evaluation": run, "round": 0}
    job.intake(state)
    job.plan(state)
    job.discover(state)
    job.acquire(state)
    job.compare(state)
    job.counter(state)
    job.assess(state)
    job.verify(state)
    report = job.assemble(job.get("verified"))
    return fixture, run, report, trace


def test_figure_decisive_full_pipeline_positive_and_negative_control(tmp_path):
    fixture = _load_fixture()
    # Positive end-to-end case: clean digital prose -> text_first -> reading_request(p.2) -> render -> visual confirmation -> verified report
    _, pos_run, pos_report, pos_trace = _run_figure_pipeline(
        tmp_path / "pos", fixture["paper_file"], confirm_visual=True,
    )
    assert pos_trace["reading_modes"] == ["text", "pdf"]
    assert pos_trace["page2_text_has_gate"] is False
    assert len(pos_trace["visual_checks"]) == 1
    assert any("compare-focused" in op for op in pos_trace["compare_ops"])

    comp = pos_report["comparisons"][0]
    assert comp["relationship"] == fixture["expected_relationship"]
    assert comp["claim"] == f"{pos_run}:S1"
    work_record = pos_report["works"][0]
    assert comp["work"] == work_record["id"]
    assert work_record["reading"]["reading_mode"] == "text_first"
    assert work_record["reading"]["sha256"] == fixture["paper_sha256"]
    assert work_record["reading"]["targeted_reviews"][0]["pages"] == [1, 2]
    proof = comp["shared_feature"]
    assert proof["synopsis_evidence"] == f"{pos_run}:S1"
    ev_by_id = {e["id"]: e for e in pos_report["evidence"]}
    cited = ev_by_id[proof["source_evidence"]]
    assert cited["access"] == "visual_observation" and cited["confirmed"] is True
    assert cited["locator"].startswith(f"Page {fixture['expected_figure_page']} · ")
    assert cited["url"].endswith(f"#page={fixture['expected_figure_page']}")
    assert cited["version"] == fixture["paper_sha256"]
    assert cited["image_sha256"]

    # Negative control: obscured diagram & unconfirmed visual observation stays unresolved even if compare tries to claim overlap
    _, ctrl_run, ctrl_report, ctrl_trace = _run_figure_pipeline(
        tmp_path / "ctrl", fixture["control_paper_file"], confirm_visual=False, try_bad_claim=True,
    )
    assert ctrl_trace["reading_modes"] == ["text", "pdf"]
    assert ctrl_report["comparisons"][0]["relationship"] == fixture["control_expected_relationship"]
    assert ctrl_report["works"][0]["reading"]["sha256"] == fixture["control_sha256"]
