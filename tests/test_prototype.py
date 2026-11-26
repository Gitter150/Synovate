"""Behavioral regressions for the prototype architecture cleanup."""
import io
import json
from uuid import uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from reportlab.pdfgen.canvas import Canvas

from synovate.api import create_app
from synovate.config import Blocked, Settings
from synovate.demo import DEMO_TEXT, DemoModels
from synovate.domain import PanelAssessment, Probe, Proposal
from synovate.evidence import record_batches
from synovate.gateway import Gateway, MeteredResponse
from synovate.models import Models
from synovate.reader import read_pdf, render_original_page
from synovate.storage import Store, atomic, digest
from synovate.transport import Transport
from synovate.workflow import worker


def running_store(tmp_path, values=None):
    store = Store(Settings(tmp_path, values or {}))
    run = store.submit("fixture", "input.txt", b"public fixture", "txt", "")
    assert store.claim() == run
    return store, run


@pytest.mark.parametrize("relationship", ["overlap", "partial_overlap", "supported_difference", "unknown"])
def test_missing_two_sided_proof_is_repaired_and_billed_instead_of_silently_lost(tmp_path, relationship):
    from synovate.domain import Comparison
    store, run = running_store(tmp_path)
    calls = []
    row = {"claim": "claim", "work": "work", "relationship": relationship, "reason": "A feature relation",
           "evidence": ["source"], "uncertainty": [], "shared_feature": None, "documented_contrast": None}
    def send(secret, repair):
        calls.append(repair)
        if repair:
            assert "both evidence IDs and exact quotations" in repair
            row["shared_feature"] = {"feature": "Validation", "synopsis_quote": "Validate inputs",
                "synopsis_evidence": "claim", "source_quote": "Validate inputs", "source_evidence": "source"}
        return MeteredResponse(json.dumps(row), 1000, 100)
    output = Gateway(store).run(run, "comparison", route="router", kind="paid", credentials=[("key", "value")],
                                send=send, schema=Comparison)
    assert len(calls) == (1 if relationship == "unknown" else 2)
    assert output["relationship"] == relationship
    if relationship != "unknown":
        assert output["shared_feature"]["synopsis_quote"] == "Validate inputs"
    with store.db() as db:
        assert db.execute("SELECT SUM(charge) FROM attempts").fetchone()[0] == 1000 * len(calls)


def test_failed_resume_requeues_without_retaining_execution_slot(tmp_path):
    store, run = running_store(tmp_path)
    store.finish(run, "failed", "synthetic")
    store.request(run, "resume")
    assert store.claim() == run
    assert store.get(run)["status"] == "running"


def test_waiting_job_does_not_block_other_uploads_and_retries_when_due(tmp_path):
    store, run = running_store(tmp_path)
    store.finish(run, "waiting_retry", "quota", 10**12)
    other = store.submit("second", "input.txt", b"second", "txt", "")
    assert store.claim() == other
    store.finish(other, "completed")
    assert store.claim() is None
    with store.db(True) as db:
        db.execute("UPDATE evaluations SET retry_at=1 WHERE id=?", (run,))
    assert store.claim() == run


def test_no_deadline_wait_can_be_resumed_without_blocking_queue(tmp_path):
    store, run = running_store(tmp_path)
    store.finish(run, "waiting_retry", "operator needed")
    other = store.submit("second", "input.txt", b"second", "txt", "")
    assert store.claim() == other
    store.finish(other, "completed")
    store.request(run, "resume")
    assert store.claim() == run


def test_billed_malformed_output_preserves_actual_usage_without_an_overrun_gate(tmp_path):
    store, run = running_store(tmp_path)
    gateway = Gateway(store)
    gateway.pace = lambda *_: None
    responses = iter([MeteredResponse("invalid", 100_000, 120_000),
                      MeteredResponse('{"label":"recovered"}', 200_000, 130_000)])
    assert gateway.run(run, "call", route="router", kind="paid", credentials=[("fake", "")],
        schema=Probe, charge=1, tokens=1, send=lambda *_: next(responses)) == {"label": "recovered"}
    with store.db() as db:
        assert db.execute("SELECT SUM(tokens),SUM(charge) FROM attempts").fetchone()[:] == (250_000, 300_000)


def test_pdf_locators_are_rejected_and_visual_labels_are_preserved():
    value = {"title": "Test", "summary": "Test", "sections": [], "claims": [
        {"text": "Claim", "locator": 2, "kind": "method", "origin": "explicit", "passage": "x" * 1200}],
        "visuals": [{"page": 2, "kind": "diagram", "description": "Flow", "labels": [str(i) for i in range(20)],
                     "edges": [str(i) for i in range(18)], "uncertainty": []}], "contradictions": [], "unknowns": []}
    parsed = Proposal.model_validate(value, context={"locator_limit": 2, "medium": "pdf"})
    assert len(parsed.visuals[0].labels) == 20 and len(parsed.claims[0].passage) == 1200
    value["claims"][0]["locator"] = 99
    with pytest.raises(ValidationError, match="outside"):
        Proposal.model_validate(value, context={"locator_limit": 2, "medium": "pdf"})
    assert value["claims"][0]["locator"] == 99


def test_evidence_batching_never_drops_a_late_qualifier():
    records = [{"id": str(i), "passage": "body" * 100} for i in range(20)]
    records[-1]["passage"] = "Decisive exception in the appendix"
    batches = list(record_batches(records, 1200))
    assert len(batches) > 1
    assert [row for batch in batches for row in batch] == records


def vector_document(pages):
    buffer = io.BytesIO()
    canvas = Canvas(buffer)
    for n in range(1, pages + 1):
        canvas.drawString(50, 700, f"Method on page {n}")
        canvas.rect(50, 450, 100, 100)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def test_long_paper_orientation_inspects_every_page_including_late_appendix(tmp_path):
    store, run = running_store(tmp_path)
    raw = vector_document(30)
    seen = []
    class Source:
        def fetch_pdf(self, run, url, file):
            atomic(file, raw)
            return digest(raw)
    class Model:
        def direct(self, run, operation, schema, task, medium, payload):
            from pypdf import PdfReader
            for page in PdfReader(io.BytesIO(payload)).pages:
                seen.append(page.extract_text().strip())
            return {"observations": []}
    manifest = read_pdf(run, "https://arxiv.org/pdf/2401.00001", Source(), Model(), store, ["decisive mechanism"])
    assert all(p["status"] == "oriented" for p in manifest["pages"])
    assert "Method on page 18" in seen and "Method on page 30" in seen
    assert manifest["termination"] == "coverage"


def test_pdf_fallback_uses_complete_page_images_and_shared_attempt_budget(tmp_path, monkeypatch):
    store, run = running_store(tmp_path, {"GEMINI_API_KEY": "first", "GEMINI_BACKUP_API_KEY": "second",
        "OPENROUTER_API_KEY": "router", "SYNOVATE_GEMINI_FREE_CONFIRMED": "true"})
    raw = vector_document(2)
    calls = []
    def respond(req):
        calls.append(req.url.host)
        if req.url.host == "generativelanguage.googleapis.com":
            return httpx.Response(503)
        body = json.loads(req.content)
        assert body["model"] == store.settings.router and body["provider"]["allow_fallbacks"]
        content = body["messages"][1]["content"]
        assert len([p for p in content if p["type"] == "image_url"]) == 2
        assert all(p["type"] != "file" for p in content)
        return httpx.Response(200, json={"choices": [{"finish_reason": "stop", "message": {
            "content": '{"label":"recovered"}'}}], "usage": {"cost": 0.001, "total_tokens": 500}})
    monkeypatch.setattr(Gateway, "pace", lambda *_: None)
    model = Models(store, Transport(httpx.Client(transport=httpx.MockTransport(respond))))
    assert model.direct(run, "pdf", Probe, "Read pages", "pdf", raw) == {"label": "recovered"}
    assert calls == ["generativelanguage.googleapis.com"] * 2 + ["openrouter.ai"]
    assert store.result(run, "request:pdf:openrouter")["route"] == store.settings.router
    assert len(store.result(run, "input:pdf:openrouter")["image_sha256"]) == 2
    # Once a route works, do not probe the same failed direct service for every paper unit.
    assert model.direct(run, "second-pdf", Probe, "Read other pages", "pdf", raw) == {"label": "recovered"}
    assert calls.count("generativelanguage.googleapis.com") == 2


def test_cancelled_document_operation_never_falls_back(tmp_path, monkeypatch):
    store, run = running_store(tmp_path, {"GEMINI_API_KEY": "fake", "OPENROUTER_API_KEY": "fake"})
    store.request(run, "cancel")
    def network(req):
        pytest.fail("Cancellation reached the network")
    model = Models(store, Transport(httpx.Client(transport=httpx.MockTransport(network))))
    with pytest.raises(Blocked) as error:
        model.direct(run, "pdf", Probe, "Read", "text", "text")
    assert error.value.status == "cancelled"


def test_public_pdf_redirects_recheck_destinations_and_drop_authorization():
    seen = []
    def network(req):
        seen.append(req)
        if len(seen) == 1:
            return httpx.Response(302, headers={"Location": "https://papers.example.org/doc.pdf"})
        assert "Authorization" not in req.headers
        return httpx.Response(302, headers={"Location": "https://127.0.0.1/private.pdf"})
    transport = Transport(httpx.Client(transport=httpx.MockTransport(network)))
    with pytest.raises(Exception, match="unapproved_destination"):
        transport.call("GET", "https://arxiv.org/pdf/2401.00001", mode="bytes", public_pdf=True,
                       headers={"Authorization": "synthetic"})
    assert len(seen) == 2


def test_repeated_upload_reuses_completed_result_but_fresh_is_explicit(tmp_path):
    settings = Settings(tmp_path, {})
    store = Store(settings)
    first = store.submit("original", "input.txt", b"synopsis", "txt", "")
    assert store.claim() == first
    store.save(first, "report", {"assessment_status": "complete"})
    store.finish(first, "completed")
    with TestClient(create_app(settings), base_url="http://127.0.0.1") as client:
        token = uuid4().hex
        form = {"request_id": token}
        upload = {"file": ("input.txt", b"synopsis", "text/plain")}
        assert client.post("/api/evaluations", data=form, files=upload).json()["id"] == first
        assert client.post("/api/evaluations", data=form, files=upload).json()["id"] == first
        fresh = client.post("/api/evaluations", data={"request_id": uuid4().hex, "fresh": "true"}, files=upload)
        assert fresh.json()["id"] != first


def test_one_full_assessment_and_one_material_challenge_with_original_source_evidence(tmp_path, monkeypatch):
    store = Store(Settings(tmp_path, {}))
    run = store.submit("demo", "demo.txt", DEMO_TEXT.encode(), "txt", "", True)
    original = DemoModels.reason
    calls = []
    def reason(self, evaluation, operation, schema, task, records, **kwargs):
        calls.append(schema.__name__)
        if schema.__name__ == "MaterialChallenge":
            assert records["evidence"] and records["synopsis_text"]
            assert records["comparisons"][0]["relationship"] == "partial_overlap"
        return original(self, evaluation, operation, schema, task, records, **kwargs)
    monkeypatch.setattr(DemoModels, "reason", reason)
    assert worker(store, once=True) == run
    assert store.get(run)["status"] == "completed"
    assert calls.count("PanelAssessment") == 1 and calls.count("MaterialChallenge") == 1
    assert store.result(run, "report")["review"]["verdict"] == "needs_revision"


@pytest.mark.parametrize("provider_failure", [False, True])
def test_unresolved_scientific_comparison_cannot_become_approval(tmp_path, monkeypatch, provider_failure):
    store = Store(Settings(tmp_path, {}))
    run = store.submit("demo", "demo.txt", DEMO_TEXT.encode(), "txt", "", True)
    original = DemoModels.reason
    def reason(self, evaluation, operation, schema, task, records, **kwargs):
        if provider_failure and operation.startswith("model:check-comparisons:"):
            raise Blocked("The comparison provider is unavailable.", code="temporary_service")
        result = original(self, evaluation, operation, schema, task, records, **kwargs)
        if schema is PanelAssessment:
            result["contribution_basis"] = "scientific"
            result["material_comparisons"] = ["nonexistent"]
            for row in result["judgments"].values():
                row.update(status="sound", defect=None)
        return result
    monkeypatch.setattr(DemoModels, "reason", reason)
    worker(store, once=True)
    report = store.result(run, "report")
    assert report["assessment_status"] == "incomplete" and report["review"]["verdict"] is None
    assert report["incomplete_reason"] == ("operational" if provider_failure else "substantive")
    assert next(r for r in report["review"]["judgments"] if r["criterion"] == "contribution")["assessment"] == "uncertain"


def test_vector_page_and_small_region_are_rendered_without_image_objects():
    raw = vector_document(1)
    from pypdf import PdfReader
    assert not PdfReader(io.BytesIO(raw)).pages[0].images
    assert render_original_page(raw, 1).startswith(b"\x89PNG")
    assert render_original_page(raw, 1, region=(0, 0, .5, .5)).startswith(b"\x89PNG")


@pytest.mark.parametrize("confirmed", [False, True])
def test_paper_diagram_comparison_requires_confirmed_visual_grounding(confirmed):
    from synovate.assessment import apply_comparison_checks, ground_analysis
    source = {"id": "image", "work": "paper", "access": "visual_observation", "confirmed": confirmed,
              "passage": "Validation precedes release."}
    raw = {"comparisons": [{"claim": "claim", "work": "paper", "relationship": "partial_overlap",
        "reason": "Both gate release on validation.", "evidence": ["image"], "uncertainty": []}],
        "candidates": [], "gaps": [], "follow_up": []}
    result = ground_analysis(raw, [{"id": "claim"}], [{"id": "paper"}], [source])
    assert result["comparisons"][0]["relationship"] == ("partial_overlap" if confirmed else "unknown")
    if confirmed:
        result["comparisons"][0]["assertion"] = "comparison"
        assertion = {"id": "comparison", "claim": "claim", "primary_evidence": ["image"],
                     "evidence": ["claim", "image"]}
        proof = {"assertion": "comparison", "relationship": "partial_overlap", "reason": "Same gate ordering.",
            "evidence": ["image"], "shared_feature": {"feature": "Pre-release validation",
                "synopsis_evidence": "claim", "synopsis_quote": "Validate before release.",
                "source_evidence": "image", "source_quote": ""}}
        findings = apply_comparison_checks(result, [assertion], [proof], {"image": source},
                                          {"claim": "Validate before release."})
        assert findings[0]["status"] == "supported"


def test_paper_scan_transcription_survives_without_a_text_index_match(tmp_path):
    store, run = running_store(tmp_path)
    raw = vector_document(8)
    class Source:
        def fetch_pdf(self, run, url, file):
            atomic(file, raw)
            return digest(raw)
    class Model:
        def direct(self, *args):
            return {"observations": [{"page": 4, "section": "Method", "description": "Input restriction",
                "quotation": "Requires a verified input.", "visual": False, "unknowns": []}]}
        def reason(self, *args, **kwargs):
            assert len(kwargs["images"]) == 1
            return {"confirmed": ["0"], "transcription": {"0": "Requires a verified input."}, "uncertainties": []}
    manifest = read_pdf(run, "https://arxiv.org/pdf/2401.00001", Source(), Model(), store, ["input restriction"])
    assert manifest["observations"][0]["grounding"] == "verified_transcription"
    assert manifest["observations"][0]["quotation"] == "Requires a verified input."


def test_explicit_resume_allows_another_bounded_cycle_without_erasing_attempts(tmp_path):
    from synovate.gateway import ProviderError
    store, run = running_store(tmp_path)
    gateway = Gateway(store)
    gateway.pace = lambda *_: None
    def unavailable(*_):
        raise ProviderError("temporary_service", retry=True, cost=0)
    with pytest.raises(Blocked):
        gateway.run(run, "operation", route="router", kind="paid", credentials=[("fake", "")], send=unavailable)
    with pytest.raises(Blocked, match="exhausted"):
        gateway.run(run, "operation", route="router", kind="paid", credentials=[("fake", "")], send=unavailable)
    store.finish(run, "failed")
    store.request(run, "resume")
    assert store.claim() == run
    assert gateway.run(run, "operation", route="router", kind="paid", credentials=[("fake", "")],
                       send=lambda *_: ("recovered", 100)) == "recovered"
    with store.db() as db:
        assert db.execute("SELECT COUNT(*) FROM attempts").fetchone()[0] == 4
        assert db.execute("SELECT operation FROM attempts ORDER BY id DESC LIMIT 1").fetchone()[0] == "operation:retry:1"


def test_resume_retries_failed_search_without_replaying_a_success(tmp_path, monkeypatch):
    from synovate.research import Research
    store, run = running_store(tmp_path)
    calls = []
    failing = True
    def respond(req):
        calls.append(str(req.url))
        return httpx.Response(503) if failing else httpx.Response(200, json={"message": {"items": []}})
    monkeypatch.setattr(Gateway, "pace", lambda *_: None)
    research = Research(store, Transport(httpx.Client(transport=httpx.MockTransport(respond))))
    first = research.search(run, "crossref", "public mechanism")
    assert first["status"] == "failed" and len(calls) == 3
    store.finish(run, "failed")
    store.request(run, "resume")
    store.claim()
    failing = False
    recovered = research.search(run, "crossref", "public mechanism")
    assert recovered["status"] == "success" and len(calls) == 4
    assert research.search(run, "crossref", "public mechanism") == recovered and len(calls) == 4
    assert store.result(run, "previous:" + first["id"] + ":failed")["status"] == "failed"


@pytest.mark.parametrize("document", ["paper", "supplement"])
@pytest.mark.parametrize("version_changed", [False, True])
def test_decisive_comparison_question_drives_targeted_paper_rereading(tmp_path, document, version_changed):
    from synovate.domain import Analysis
    from synovate.research import paper
    from synovate.workflow import Evaluation
    store, run = running_store(tmp_path)
    raw = vector_document(8)
    claim = {"id": f"{run}:S1", "kind": "contribution", "text": "A method contribution",
             "passage": "Validate before release.", "locator": 1, "medium": "text", "access": "verified_passage"}
    work = {**paper("Related method", text="Method abstract"), "id": f"{run}:W1", "reading": {
        "url": "https://arxiv.org/pdf/2401.00001", "sha256": digest(b"old") if version_changed else digest(raw), "page_count": 8,
        "pages": [{"page": n, "status": "oriented"} for n in range(1, 9)], "observations": []}}
    if document == "supplement":
        work["reading"]["supplement"] = {**work["reading"], "url": "https://arxiv.org/pdf/2401.00002"}
    job = Evaluation(store, run, None)
    job.save("proposal", {"evidence": [claim], "content": {"unknowns": []}})
    job.save("synopsis_context", [claim])
    job.save("works:0", {"selected": [work], "found": 1})
    calls = []
    class Source:
        def fetch_pdf(self, evaluation, url, file):
            atomic(file, raw)
            return digest(raw)
    class Model:
        def direct(self, evaluation, operation, schema, task, medium, content):
            calls.append("targeted")
            return {"observations": [{"page": 4, "section": "Method", "description": "Decisive mechanism",
                "quotation": "Method on page 4", "visual": False, "unknowns": []}]}
        def reason(self, evaluation, operation, schema, task, records):
            assert schema is Analysis
            focused = "compare-focused" in operation
            calls.append("focused" if focused else "initial")
            source = next((row for row in records["evidence"] if row["access"] == "full_text"), records["evidence"][0])
            return {"comparisons": [{"claim": claim["id"], "work": work["id"],
                "relationship": "partial_overlap" if focused else "unknown", "reason": "Method comparison",
                "evidence": [source["id"]], "uncertainty": []}], "candidates": [], "gaps": [], "follow_up": [],
                "reading_requests": [] if focused else [{"claim": claim["id"], "document": document,
                    "page": 4, "question": "Check the decisive mechanism"}]}
    job.research, job.models = Source(), Model()
    job.compare({"round": 0})
    assert calls == ["initial", "targeted"] + ([] if version_changed else ["focused"])
    assert job.get("analysis:0")["comparisons"][0]["relationship"] == ("unknown" if version_changed else "partial_overlap")
    source = job.selected(0)[0]["reading"]
    if document == "supplement":
        source = source["supplement"]
    assert source["targeted_reviews"][0]["pages"] == [3, 4, 5]
    if version_changed:
        assert "version changed" in source["targeted_reviews"][0]["unresolved"][0]
        assert not source["observations"]
    assert not job.get("works:0")["selected"][0]["reading"]["observations"]


def test_unclassified_method_cannot_disappear_from_the_comparison(tmp_path):
    from synovate.research import paper
    from synovate.workflow import Evaluation
    store, run = running_store(tmp_path)
    claim = {"id": f"{run}:S1", "kind": "method", "text": "A new mechanism",
             "passage": "A new mechanism", "locator": 1, "medium": "text", "access": "verified_passage"}
    work = {**paper("Related method", text="Method abstract"), "id": f"{run}:W1"}
    job = Evaluation(store, run, None)
    job.save("proposal", {"evidence": [claim], "content": {"unknowns": []}})
    job.save("synopsis_context", [claim])
    job.save("works:0", {"selected": [work], "found": 1})
    class Model:
        def reason(self, *args):
            return {"comparisons": [], "candidates": [], "gaps": [], "follow_up": []}
    job.models = Model()
    job.compare({"round": 0})
    rows = job.get("analysis:0")["comparisons"]
    assert len(rows) == 1 and rows[0]["claim"] == claim["id"] and rows[0]["relationship"] == "unknown"


def test_completed_result_policy_identity_ignores_comments_but_tracks_changed_prompts(tmp_path):
    from synovate.config import policy_digest
    file = tmp_path / "policy.py"
    file.write_text('"""First description"""\nPROMPT = "Read all pages"\n', encoding="utf-8")
    first = policy_digest([file])
    file.write_text('"""Reworded description"""\n# extra comment\nPROMPT="Read all pages"\n', encoding="utf-8")
    assert policy_digest([file]) == first
    file.write_text('PROMPT="Read only the first page"\n', encoding="utf-8")
    assert policy_digest([file]) != first


def test_source_evidence_ids_distinguish_versions_and_merge_duplicate_context():
    from synovate.reader import work_evidence
    observation = {"page": 1, "section": "Method", "description": "A documented input condition.",
                   "quotation": "Use verified inputs.", "visual": False, "grounding": "exact_text",
                   "image_sha256": "image", "unknowns": ["First qualification"]}
    work = {"id": "paper", "kind": "paper", "text": "", "reading": {
        "url": "https://papers.example.org/paper.pdf", "sha256": "first-version",
        "observations": [observation, {**observation, "unknowns": ["Second qualification"]}]}}
    first = work_evidence([work])
    assert len(first) == 1 and first[0]["unknowns"] == ["First qualification", "Second qualification"]
    work["reading"]["sha256"] = "second-version"
    assert work_evidence([work])[0]["id"] != first[0]["id"]


def test_replaced_key_does_not_inherit_the_old_keys_cooldown(tmp_path):
    store, _ = running_store(tmp_path)
    gateway = Gateway(store)
    gateway.cooldown(gateway.credential_route("gemini", "primary", "expired-value"), 600)
    assert not gateway.available("gemini", [("primary", "expired-value")])
    assert gateway.available("gemini", [("primary", "replacement-value")]) == [("primary", "replacement-value")]
    with store.db() as db:
        names = [row[0] for row in db.execute("SELECT route FROM cooldowns")]
    assert "expired-value" not in str(names) and "replacement-value" not in str(names)


@pytest.mark.parametrize("select_repository", [False, True])
def test_source_screening_controls_repository_inspection_and_can_exclude_all(tmp_path, select_repository):
    from synovate.domain import ReadingShortlist
    from synovate.research import paper
    from synovate.workflow import Evaluation
    store, run = running_store(tmp_path)
    claim = {"id": f"{run}:S1", "kind": "method", "text": "A streaming method"}
    repo = {**paper("example/relevant", text="A streaming method", identifier="github:example/relevant"),
            "kind": "repo"}
    unrelated = {**paper("example/links", text="A general link collection", identifier="github:example/links"),
                 "kind": "repo"}
    job = Evaluation(store, run, None)
    job.save("proposal", {"evidence": [claim], "content": {"unknowns": []}})
    job.save("discovery:0", [{"id": "search", "source": "github", "terms": "streaming method",
                             "works": [unrelated, repo, paper("Unrelated paper", text="Another topic")]}])
    inspected = []
    class Model:
        def reason(self, evaluation, operation, schema, task, records):
            assert schema is ReadingShortlist
            work = next(w for w in records["works"] if w["title"] == repo["title"])
            return {"selected": [{"work": work["id"], "claims": [claim["id"]],
                                  "reason": "Relevant mechanism"}] if select_repository else []}
    class Research:
        def readme(self, evaluation, work):
            inspected.append(work["title"])
            return {**work, "readme": "Documented mechanism"}
        def inspect_repository(self, evaluation, work, terms):
            return work
    job.models, job.research = Model(), Research()
    job.acquire({"round": 0})
    saved = job.get("works:0")["selected"]
    assert len(saved) == 3  # Excluded candidates remain visible as shallow evidence.
    assert inspected == ([repo["title"]] if select_repository else [])
    assert sum(w["comparison_selected"] for w in saved) == int(select_repository)
    if not select_repository:
        job.save("synopsis_context", [])
        # No comparator should run on explicitly excluded sources.
        job.compare({"round": 0})
        assert not job.get("analysis:0")["comparisons"]


@pytest.mark.parametrize("changed_source", [False, True])
def test_refinement_reuses_unchanged_documents_and_comparisons(tmp_path, monkeypatch, changed_source):
    from synovate.domain import Analysis, ReadingShortlist
    from synovate.research import paper
    from synovate.workflow import Evaluation
    store, run = running_store(tmp_path)
    claim = {"id": f"{run}:S1", "kind": "contribution", "text": "A method contribution",
             "passage": "Validate inputs", "locator": 1, "medium": "text", "access": "verified_passage"}
    work = paper("Related method", identifier="paper:related", url="https://example.org/work",
                 pdf="https://example.org/first.pdf", text="A related method")
    job = Evaluation(store, run, None)
    job.save("proposal", {"evidence": [claim], "content": {"unknowns": []}})
    job.save("synopsis_context", [claim])
    job.save("discovery:0", [{"id": "first", "source": "crossref", "terms": "method", "works": [work]}])
    reads, comparisons = [], []
    def read(run, source, *args):
        reads.append(source["pdf"])
        return {"url": source["pdf"], "sha256": digest(source["pdf"].encode()), "page_count": 1,
                "pages": [{"page": 1, "status": "oriented"}], "observations": [
                    {"page": 1, "section": "Method", "description": "A related mechanism",
                     "quotation": "Validate inputs", "visual": False, "grounding": "exact_text",
                     "image_sha256": "page-image", "unknowns": []}]}
    monkeypatch.setattr("synovate.workflow.read_paper", read)
    class Model:
        def reason(self, evaluation, operation, schema, task, records):
            if schema is ReadingShortlist:
                return {"selected": [{"work": records["works"][0]["id"], "claims": [claim["id"]],
                                      "reason": "A related mechanism"}]}
            assert schema is Analysis
            comparisons.append(operation)
            return {"comparisons": [{"claim": claim["id"], "work": records["works"][0]["id"],
                "relationship": "unknown", "reason": "Mechanism remains unresolved",
                "evidence": [records["evidence"][0]["id"]], "uncertainty": []}],
                "candidates": [], "gaps": [], "follow_up": []}
    job.models = Model()
    job.acquire({"round": 0})
    job.compare({"round": 0})
    if changed_source:
        # A newer candidate URL must not inherit the previous PDF's reading.
        updated = {**work, "pdf": "https://example.org/second.pdf"}
        job.save("discovery:1", [{"id": "changed", "source": "crossref-id", "terms": "method", "works": [updated]}])
        # Present refreshed metadata without silently treating the old PDF as the new one.
        monkeypatch.setattr(job, "all_attempts", lambda index: job.get("discovery:1"))
    else:
        job.save("discovery:1", [{"id": "again", "source": "crossref", "terms": "another method query", "works": [work]}])
    job.acquire({"round": 1})
    job.compare({"round": 1})
    assert len(reads) == len(comparisons) == (2 if changed_source else 1)
    assert job.get("analysis:1")["comparisons"]


def test_router_schema_constrains_visual_and_repair_commitment_ids_and_inference_length():
    from synovate.domain import MaterialChallenge, QualifiedInference, VisualCheck
    from synovate.models import router_schema

    challenge = router_schema(MaterialChallenge, {
        "concerns": [{"id": "run:defect:1"}], "issues": ["contribution"],
        "proposal": [{"id": "run:S1"}], "synopsis_text": [],
    })
    assert challenge["$defs"]["ConfirmedDefect"]["properties"]["central_evidence"]["enum"] == ["run:S1"]
    assert challenge["$defs"]["ReferenceAnswerUse"]["properties"]["reference_evidence"]["enum"] == ["run:S1"]
    visual = router_schema(VisualCheck, [{"id": "0"}, {"id": "1"}])
    assert visual["properties"]["confirmed"]["items"]["enum"] == ["0", "1"]
    assert QualifiedInference.model_validate({
        "assertion": "run:originality", "text": "a" * 900, "evidence": ["run:S1"],
    }).text == "a" * 900
