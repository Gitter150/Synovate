import io
import sqlite3
from pathlib import Path
from uuid import uuid4

import portalocker
import pytest
from docx import Document
from fastapi.testclient import TestClient
from langgraph.checkpoint.sqlite import SqliteSaver
from pypdf import PdfReader

from synovate.api import create_app
from synovate.assessment import RUBRIC, adjudicate, checks, final_judgments, local_id, resolve_judgments
from synovate.config import Blocked, Settings
from synovate.demo import DEMO_TEXT, DemoModels
from synovate.domain import AssertionVerification, PanelAssessment, Proposal, Review, RubricVerification
from synovate.storage import Store
from synovate.transport import Transport
from synovate.workflow import Evaluation, worker


@pytest.fixture
def settings(tmp_path):
    return Settings(tmp_path, {"OPENROUTER_API_KEY": "DO_NOT_EXPOSE_SYNTHETIC_SECRET"})


def submit_demo(store, key="demo"):
    return store.submit(key, "campus.txt", DEMO_TEXT.encode(), "txt", "", demo=True)


def test_evidence_check_accepts_local_corroboration_and_ignores_unsolicited_candidate():
    run = "trial"
    analysis = {
        "comparisons": [
            {
                "claim": "S1: Short description",
                "work": "primary",
                "relationship": "partial_overlap",
                "evidence": ["passage", "context", "trial:S1"],
                "reason": "Cited comparison.",
            }
        ],
        "candidates": [],
    }
    review = {
        "judgments": [{"criterion": c, "evidence": [], "reason": "Reason"} for c in RUBRIC["criteria"]],
        "candidates": [{"candidate": "unproposed", "related": ["claim"]}],
        "reason": "Reason",
        "originality": "Reason",
        "engineering": "Reason",
        "education": "Reason",
    }
    evidence = [
        {"id": "passage", "work": "primary", "access": "full_text"},
        {"id": "context", "work": "secondary", "access": "abstract_only"},
    ]
    assertions = checks(
        analysis, review, [{"id": "trial:S1"}], evidence, [{"id": "trial:primary"}, {"id": "secondary"}], run
    )
    assert assertions[0]["evidence"] == ["trial:S1", "passage", "context"]
    assert analysis["comparisons"][0]["work"] == "trial:primary"
    assert analysis["comparisons"][0]["evidence"] == ["passage", "context"]
    assert review["candidates"] == []
    analysis["comparisons"][0]["evidence"] = ["missing"]
    analysis["candidates"] = [{"evidence": ["S1"], "motivation": "Local proposal evidence."}]
    review["candidates"] = [{"candidate": "R1", "related": ["context"], "distinction": "Distinct."}]
    assertions = checks(
        analysis, review, [{"id": "trial:S1"}], evidence, [{"id": "trial:primary"}, {"id": "secondary"}], run
    )
    assert analysis["comparisons"] == []
    recommendation = next(item for item in assertions if item["type"] == "recommendation")
    assert recommendation["related_works"] == ["secondary"]


def test_counter_search_enriches_one_seed_and_one_repository(settings):
    from synovate.research import normalize

    store = Store(settings)
    run = submit_demo(store)
    evaluation = Evaluation(store, run, None)
    seeds = normalize("scholar", {"data": [{"title": "Candidate paper", "paperId": "f" * 40}]})
    repos = normalize("github", {"items": [{"full_name": "public/example"}]})
    calls = []

    class Research:
        def search(self, evaluation, source, terms, purpose):
            calls.append((source, terms))
            works = {"scholar": seeds, "github": repos, "related": []}[source]
            return {"id": f"{purpose}:{source}", "works": works}

        def readme(self, evaluation, work, counter=False):
            assert counter
            return {**work, "readme": "Pinned source excerpt"}

    queries = [{"source": "scholar", "terms": "prior term"}, {"source": "github", "terms": "repository"}]
    store.save(run, "analysis:0", {"candidates": [{"queries": queries}, {"queries": queries}]})
    store.save(run, "works:0", {"selected": []})
    store.save(run, "checked_analysis:0", {"comparisons": []})
    store.save(run, "candidate_generation", store.result(run, "analysis:0"))
    evaluation.research = Research()
    evaluation.counter({"round": 0})
    assert calls.count(("related", "f" * 40)) == 1
    works = store.result(run, "counter_works")
    assert [work["readme"] for work in works if "readme" in work] == ["Pinned source excerpt"]


def test_offline_vertical_slice(settings):
    store = Store(settings)
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")
    key = uuid4().hex
    first = client.post("/api/demo", data={"request_id": key})
    assert first.status_code == 201
    run = first.json()["id"]
    assert client.post("/api/demo", data={"request_id": key}).json()["id"] == run
    other = submit_demo(store, "different")
    assert client.get(f"/api/evaluations/{run}").json()["status"] == "queued"
    assert worker(store, once=True) == run
    data = client.get(f"/api/evaluations/{run}").json()
    assert data["status"] == "completed", data
    assert all(stage["completed"] for stage in data["stages"])
    assert data["usage"]["model_attempts"] == 0
    assert sorted(data["formats"]) == ["docx", "pdf"]
    assert store.get(other)["status"] == "queued"
    report = client.get(f"/api/evaluations/{run}/report").json()
    assert report["demo"] and report["review"]["verdict"] == "needs_revision"
    assert report["comparisons"][0]["evidence"][0] in {item["id"] for item in report["evidence"]}
    assert "DO_NOT_EXPOSE" not in str(data) + str(report)
    document = client.get(f"/api/evaluations/{run}/downloads/docx")
    assert document.status_code == 200
    assert "Needs revision" in [p.text for p in Document(io.BytesIO(document.content)).paragraphs]
    pdf = client.get(f"/api/evaluations/{run}/downloads/pdf")
    assert pdf.status_code == 200
    assert "Needs revision" in PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text()


def test_queue_block_defer_and_requeue(settings):
    store = Store(settings)
    a, b = submit_demo(store, "a"), submit_demo(store, "b")
    assert store.claim() == a
    store.finish(a, "waiting_retry", "quota")
    assert store.claim() == b
    store.request(a, "defer")
    assert store.claim() == b
    store.request(a, "requeue")
    store.finish(b, "completed")
    assert store.claim() == a


def test_verified_abstention_delivers_downloads_and_releases_queue(settings, monkeypatch):
    from synovate import workflow

    store = Store(settings)
    run = submit_demo(store, "abstention")
    next_run = submit_demo(store, "next")
    original = workflow.adjudicate

    def abstain(run, analysis, review, *args):
        recommendations, _ = original(run, analysis, review, *args)
        review["verdict"] = None
        return recommendations, False

    monkeypatch.setattr(workflow, "adjudicate", abstain)
    assert worker(store, once=True) == run
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")
    endpoint = f"/api/evaluations/{run}"
    assert client.get(endpoint).json()["status"] == "completed"
    report = client.get(f"{endpoint}/report").json()
    assert report["assessment_status"] == "incomplete"
    assert report["review"]["verdict"] is None
    for fmt in ("docx", "pdf"):
        assert client.get(f"{endpoint}/downloads/{fmt}").status_code == 200
    assert store.claim() == next_run


def test_rubric_and_verifier_keep_original_synopsis_details(settings, monkeypatch):
    store = Store(settings)
    pdf = (Path(__file__).resolve().parents[1] / "benchmarks/inputs/synopsis-01.pdf").read_bytes()
    run = store.submit("protocol-context", "synopsis-01.pdf", pdf, "pdf", "")
    job = Evaluation(store, run, Transport())

    def direct(_, operation, schema, task, medium, content, *, locator_limit=None):
        assert schema is Proposal and medium == "pdf" and content == pdf
        result = DemoModels().direct(run, operation, schema, task, medium, content)
        result["claims"][0].update(locator=1, passage="Implement two simple causal anomaly scorers")
        result["sections"][0].update(locator=1)
        return result

    def reason(_, operation, schema, task, records):
        pages = {item["locator"]: item["passage"] for item in records["synopsis_text"]}
        assert "calibration median" in pages[1] and "calibration-score quantile" in pages[1]
        assert "nyc_taxi.csv" in pages[2]
        assert "twenty recorded seeds" in pages[3]
        assert all(not item["truncated"] for item in records["synopsis_text"])
        if schema is Review:
            result = DemoModels().reason(run, operation, schema, task, records)
            for judgment in result["judgments"].values():
                judgment.update(assessment="uncertain", evidence=[f"{run}:T1", f"{run}:Wunusable"])
            return result
        if schema is AssertionVerification:
            return DemoModels().reason(run, operation, schema, task, records)
        assert schema is PanelAssessment
        panel = {
            key: {"status": "sound", "reason": "The proposed design is supported.",
                  "synopsis_evidence": [f"{run}:T1", f"{run}:T3"]}
            for key in RUBRIC["criteria"]
        }
        return {"judgments": panel, "contribution_basis": "educational", "material_comparisons": [],
                "originality": "Replication", "engineering": "Integration", "education": "Useful",
                "candidates": [], "unresolved": []}

    monkeypatch.setattr(job.models, "direct", direct)
    monkeypatch.setattr(job.models, "reason", reason)
    monkeypatch.setattr(job, "inputs", lambda _: ([], []))
    state = {"round": 0}
    job.intake(state)
    job.save("analysis:0", {"comparisons": [], "candidates": []})
    job.assess(state)
    job.verify(state)
    result = store.result(run, "verified")
    assert result["review"]["verdict"] == "acceptable"
    assert result["complete"] is True


def test_unrelated_synopsis_preserves_report_after_malformed_review(settings, monkeypatch):
    store = Store(settings)
    run = submit_demo(store)
    original = DemoModels.reason

    def reason(self, evaluation, operation, schema, task, records, **kwargs):
        result = original(self, evaluation, operation, schema, task, records, **kwargs)
        if schema is Review:
            result["judgments"]["evaluation"]["assessment"] = "uncertain"
        if schema is RubricVerification:
            result["problem"] = {"status": "uncertain", "reason": "The problem could not be established.",
                                 "synopsis_evidence": []}
            result["contribution"].update(synopsis_evidence=["other-evaluation:S1"])
            result["evaluation"].update(synopsis_evidence=["other-evaluation:S1"])
        return result

    monkeypatch.setattr(DemoModels, "reason", reason)
    assert worker(store, once=True) == run
    report = store.result(run, "report")
    assert report["assessment_status"] == "incomplete"
    assert report["review"]["verdict"] is None
    assert report["gaps"] == []
    rubric = {item["criterion"]: item for item in report["review"]["judgments"]}
    assert rubric["technical"]["assessment"] == "sound"
    for field in ("problem", "contribution", "evaluation"):
        assert rubric[field]["assessment"] == "uncertain" and rubric[field]["evidence"] == []


def test_no_preliminary_rubric_request_is_needed(settings, monkeypatch):
    store = Store(settings)
    run = submit_demo(store)
    original = DemoModels.reason
    def reason(self, evaluation, operation, schema, task, records, **kwargs):
        assert operation != "model:rubric:v3"
        return original(self, evaluation, operation, schema, task, records, **kwargs)
    monkeypatch.setattr(DemoModels, "reason", reason)
    assert worker(store, once=True) == run
    assert store.result(run, "report")["review"]["verdict"] == "needs_revision"
    assert store.get(run)["status"] == "completed"


@pytest.mark.parametrize(
    ("viable", "repair_scope", "consequence", "traceable", "supported", "expected"),
    [
        (True, None, None, False, False, "acceptable"),
        (False, "within_design", "Test-label tuning biases the claimed deployment score.", True, True, "needs_revision"),
        (False, "replace_core", "The online method needs labels unavailable at inference.", True, True, "unacceptable"),
        (False, "replace_core", "Hypothetical outcomes are not evidence of a defect.", True, False, None),
        (False, "replace_core", "The method is infeasible.", False, True, None),
    ],
)
def test_final_verdict_distinguishes_optional_detail_and_material_defects(
    viable, repair_scope, consequence, traceable, supported, expected
):
    run = "calibration"
    ref = f"{run}:T1"
    raw = [
        dict(criterion=criterion, viable=True, defect=None,
             reason="The synopsis states a viable plan.", evidence=[ref], assumptions=[])
        for criterion in RUBRIC["criteria"]
    ]
    text = "Threshold selection will use the evaluation labels."
    raw[-1].update(viable=viable, defect=dict(
        quotation=text if traceable else "The proposal never explains the method.",
        repair_scope=repair_scope, consequence=consequence,
    ) if repair_scope else None)
    judgments = final_judgments(run, raw, {ref: text}, {ref}, set())
    challenge = judgments if supported else []
    issues = {"evaluation"} if not viable else set()
    judgments = resolve_judgments(judgments, challenge, issues)
    review = {"candidates": []}
    _, complete = adjudicate(run, {"comparisons": []}, review, {"findings": [], "judgments": judgments}, [], [], [])
    assert review["verdict"] == expected
    assert complete is (expected is not None)


@pytest.mark.parametrize(("viable", "references", "expected"), [
    (True, ["source"], "sound"),
    (True, ["other:T1", "source"], "uncertain"),
    (False, ["source"], "uncertain"),
    (None, ["source"], "uncertain"),
])
def test_evidence_challenge_cannot_erase_cited_agreement_or_approve_an_unresolved_defect(viable, references, expected):
    run = "case"
    ref = f"{run}:T1"
    source = f"{run}:source"
    row = dict(criterion="problem", viable=True, defect=None, reason="The purpose is clear.",
               synopsis_evidence=[ref], evidence=[source], assumptions=[])
    original = [row]
    later = [{**row, "viable": viable, "synopsis_evidence": [], "evidence": references,
              "reason": "The later response cites no original passage."}]
    prior, updated = (
        final_judgments(run, rows, {ref: "The purpose is clear."}, {source, ref}, set())
        for rows in (original, later)
    )
    problem = resolve_judgments(prior, updated, {"problem"})[0]
    assert problem["assessment"] == expected
    if expected == "sound":
        assert problem["evidence"] == [ref, source]
        assert problem["reason"] == row["reason"]


@pytest.mark.parametrize("valid_reference", [True, False])
def test_partial_originality_uses_only_the_cited_narrower_statement(valid_reference):
    run = "case"
    assertion = f"{run}:originality"
    ref = f"{run}:T1"
    assertions = [dict(id=assertion, text="A wholly novel method.", type="inference", evidence=[ref])]
    verified = {
        "findings": [dict(assertion=assertion, status="partially_supported", reason="Only integration is supported.")],
        "qualified_inferences": [dict(assertion=assertion, text="The proposal combines established methods.",
                                      evidence=[ref if valid_reference else "other-evaluation:T1"])],
        "judgments": [dict(criterion="problem", assessment="sound", assertion=f"{run}:rubric:problem",
                           reason="The proposed goal is clear.", evidence=[ref])],
    }
    review = {"candidates": []}
    adjudicate(run, {"comparisons": []}, review, verified, [], [], assertions, {ref})
    if valid_reference:
        assert review["originality"] == "Partially supported. The proposal combines established methods."
        assert assertions[0]["text"] == "The proposal combines established methods."
        assert assertions[0]["evidence"] == [ref]
    else:
        assert review["originality"] == "Unresolved within the examined evidence."
        assert assertions[0]["evidence"] == []


def test_second_worker_refused(settings):
    store = Store(settings)
    with portalocker.Lock(store.root / "worker.lock"), pytest.raises(Blocked, match="Another worker"):
        worker(store, once=True)


def test_interrupted_maintenance_does_not_enter_the_student_queue(settings):
    store = Store(settings)
    internal = store.submit("smoke-internal", "probe.txt", b"Synthetic probe", "txt", "")
    student = submit_demo(store)
    with store.db(True) as db:
        db.execute("UPDATE evaluations SET status='running' WHERE id=?", (internal,))
        db.execute("UPDATE queue_slot SET owner=? WHERE id=1", (internal,))
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")
    assert [entry["id"] for entry in client.get("/api/queue").json()] == [student]
    assert store.claim() == student
    assert store.get(internal)["status"] == "cancelled"


def test_crash_after_commit_before_checkpoint(settings, monkeypatch):
    store = Store(settings)
    run = submit_demo(store)
    assert store.claim() == run
    original = Evaluation.intake

    def crash(self, state):
        original(self, state)
        raise SystemExit("simulated process exit")

    monkeypatch.setattr(Evaluation, "intake", crash)
    with sqlite3.connect(store.root / "checkpoints.sqlite", check_same_thread=False) as db:
        graph = Evaluation(store, run, Transport()).stages(SqliteSaver(db))
        with pytest.raises(SystemExit):
            graph.invoke(
                {"evaluation": run, "round": 0}, {"configurable": {"thread_id": run}}, durability="sync"
            )
    assert store.result(run, "proposal")
    monkeypatch.setattr(Evaluation, "intake", original)

    def network(*_):
        pytest.fail("Intake was replayed after its output was committed.")

    monkeypatch.setattr(DemoModels, "direct", network)
    worker(store, once=True)
    assert store.get(run)["status"] == "completed"


def test_evidence_ownership_rejected():
    assert local_id("evaluation-1:passage", {"evaluation-2:passage"}, "evaluation-2") is None


def test_upload_validation_and_cross_site(settings):
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")
    key = uuid4().hex
    response = client.post(
        "/api/evaluations",
        data={"request_id": key},
        files={"file": ("bad.pdf", b"not pdf", "application/pdf")},
    )
    assert response.status_code == 422
    response = client.post(
        "/api/demo", data={"request_id": key}, headers={"Origin": "https://remote.example"}
    )
    assert response.status_code == 403
    response = client.post("/api/evaluations", headers={"Content-Length": "99000000"})
    assert response.status_code == 413
    assert client.get("/").status_code == 200
    assert client.get("/assets/views.js").status_code == 200


def test_status_reports_stage_revisit_and_queued_repass(settings):
    store = Store(settings)
    client = TestClient(create_app(settings), base_url="http://127.0.0.1")
    run = store.submit(uuid4().hex, "plan.txt", b"plan", "txt", "")
    assert store.claim() == run
    for name in ("intake", "plan", "discover", "acquire", "compare"):
        store.stage(run, name)
        store.stage(run, name, complete=True)
    store.save(run, "refinement:1", [{"source": "openalex", "terms": "follow-up query"}])
    store.stage(run, "discover")

    data = client.get(f"/api/evaluations/{run}").json()
    stages = {item["id"]: item for item in data["stages"]}
    assert data["current_pass"] == 2
    assert data["refinement"]["pass"] == 2
    assert data["refinement"]["query_count"] == 1
    assert stages["discover"]["revisiting"] is True
    assert stages["discover"]["pass"] == 2
    assert stages["discover"]["queued_repass"] is False
    assert stages["acquire"]["queued_repass"] is True
    assert stages["acquire"]["completed_pass"] == 1
    assert stages["compare"]["queued_repass"] is True
    assert len(data["stage_history"]) == 6
    assert data["stage_history"][-1]["id"] == "discover"
    assert data["stage_history"][-1]["pass"] == 2
