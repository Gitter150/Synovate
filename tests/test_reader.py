import io

import pypdfium2 as pdfium
import pytest
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

from synovate.config import Settings
from synovate.intake import pdf_text_index, prepare, proposal_evidence, validate
from synovate.reader import page_batches, read_paper, render_page, source_passage, work_evidence
from synovate.storage import Store, atomic, digest
from synovate.workflow import Evaluation


@pytest.fixture
def vector_pdf():
    buffer = io.BytesIO()
    canvas = Canvas(buffer)
    for page in range(1, 6):
        canvas.drawString(54, 700, f"Evidence on page {page}")
        canvas.rect(54, 580, 120, 70)
        canvas.line(174, 615, 270, 615)
        canvas.line(263, 620, 270, 615)
        canvas.line(263, 610, 270, 615)
        canvas.rect(270, 580, 90, 70)
        canvas.showPage()
    canvas.save()
    return buffer.getvalue()


def test_window_reader_renders_vector_pages_recovers_and_preserves_unread(
    tmp_path, vector_pdf, monkeypatch
):
    assert list(page_batches(5)) == [[1, 2, 3], [3, 4, 5]]
    assert not PdfReader(io.BytesIO(vector_pdf)).pages[0].images
    store = Store(Settings(tmp_path, {}))
    run = store.submit("seed", "test.txt", b"synthetic", "txt", "")
    assert store.claim() == run

    class Source:
        def resolve_pdf(self, *_):
            return ["https://arxiv.org/pdf/2206.13167"]

        def fetch_pdf(self, run, url, file):
            atomic(file, vector_pdf)
            return digest(vector_pdf)

    class Model:
        def direct(self, evaluation, operation, schema, task, medium, payload):
            assert medium == "pdf"
            assert len(PdfReader(io.BytesIO(payload)).pages) == 4
            number = 1
            return {
                "observations": [
                    {
                        "page": number,
                        "section": "Method",
                        "description": "Directed arrow between boxes",
                        "quotation": "",
                        "visual": True,
                        "unknowns": [],
                    },
                    {
                        "page": number,
                        "section": "Method",
                        "description": "Invented text should be removed",
                        "quotation": "The entire system is different",
                        "visual": False,
                        "unknowns": [],
                    },
                ]
            }

    def fail_one(document, index):
        if index == 2:
            raise pdfium.PdfiumError("synthetic unavailable page")
        return render_page(document, index)

    monkeypatch.setattr("synovate.reader.render_page", fail_one)
    work = {"id": f"{run}:work"}
    result = read_paper(run, work, Source(), Model(), store)
    assert [page["status"] for page in result["pages"]] == [
        "oriented",
        "oriented",
        "render_failed",
        "oriented",
        "oriented",
    ]
    assert [item["page"] for item in result["observations"]] == [1, 1]
    assert all(item["grounding"] == "unconfirmed" for item in result["observations"])
    assert all(item["image_sha256"] for item in result["observations"])
    assert read_paper(run, work, None, None, Store(store.settings)) == result


def test_upload_and_locator_invariants(tmp_path, vector_pdf):
    with pytest.raises(ValueError, match="one to 3"):
        validate("long.pdf", vector_pdf)
    with pytest.raises(ValueError, match="evaluator key"):
        validate("mixed.md", "# PART 2 — PRIVATE EVALUATOR ANSWER KEY".encode())
    proposal = {
        "claims": [
            {"locator": 2, "text": "claim", "passage": "", "kind": "method", "origin": "explicit"}
        ],
        "sections": [],
        "visuals": [],
    }
    from synovate.config import Blocked

    with pytest.raises(Blocked, match="outside"):
        proposal_evidence(proposal, "text", ["first line only"], "id")


def test_docx_converter_unavailable_blocks_only_intake(tmp_path, monkeypatch):
    from docx import Document

    from synovate.config import Blocked

    file = io.BytesIO()
    document = Document()
    document.add_paragraph("Local pilot proposal")
    document.save(file)
    raw = file.getvalue()
    assert validate("pilot.docx", raw)[1] == "docx"
    store = Store(Settings(tmp_path, {}))
    run = store.submit("docx", "pilot.docx", raw, "docx", "")
    monkeypatch.setattr("synovate.intake.converter", lambda settings: None)
    with pytest.raises(Blocked, match="LibreOffice") as error:
        prepare(store, store.get(run))
    assert error.value.status == "needs_input"


def test_anthology_pdf_fallback_and_supplement(tmp_path, vector_pdf, monkeypatch):
    import httpx

    from synovate.research import Research
    from synovate.transport import Transport

    primary = "https://aclanthology.org/2021.naacl-main.58.pdf"
    attachment = (
        "/anthology-files/attachments/naacl/2021.naacl-main.58.OptionalSupplementaryMaterial.pdf"
    )
    calls = []

    def request(req):
        calls.append(str(req.url))
        if req.url.host == "arxiv.org":
            return httpx.Response(404)
        if req.url.path.endswith(".pdf"):
            return httpx.Response(200, content=vector_pdf)
        return httpx.Response(
            200,
            text=f'<a href="https://example.com{attachment}">ignored</a>'
            f'<a href="{attachment.replace("main.58", "main.59")}">wrong paper</a>'
            f'<a href="{attachment.replace(".pdf", ".zip")}">archive</a><a href="{attachment}">PDF</a>',
        )

    class Model:
        def direct(self, run, operation, schema, task, medium, payload):
            return {
                "observations": [
                    {
                        "page": 1,
                        "section": "Method",
                        "description": "Verified quote",
                        "quotation": "Evidence on page 1",
                        "visual": False,
                        "unknowns": [],
                    }
                ]
            }

    store = Store(Settings(tmp_path, {}))
    run = store.submit("attachment", "sample.txt", b"Synthetic scope", "txt", "")
    assert store.claim() == run
    monkeypatch.setattr("synovate.gateway.Gateway.pace", lambda *_: None)
    research = Research(store, Transport(httpx.Client(transport=httpx.MockTransport(request))))
    work = {
        "id": f"{run}:paper",
        "url": "https://doi.org/10.18653/v1/2021.naacl-main.58",
        "pdf": "https://arxiv.org/pdf/2206.13167",
        "kind": "paper",
        "text": "",
    }
    manifest = read_paper(run, work, research, Model(), store)
    assert manifest["url"] == primary
    assert manifest["alternative_failures"][0]["url"].startswith("https://arxiv.org/")
    assert [p["status"] for p in manifest["supplement"]["pages"]] == [
        "oriented",
        "oriented",
        "oriented",
        "oriented",
        "oriented",
    ]
    evidence = work_evidence([{**work, "reading": manifest}])
    assert evidence[-1]["locator"].startswith("Supplement")
    assert calls == [
        "https://arxiv.org/pdf/2206.13167",
        primary,
        "https://aclanthology.org/2021.naacl-main.58/",
        f"https://aclanthology.org{attachment}",
    ]


def test_reader_cache_reuses_only_compatible_questions_and_skips_unread_copy(tmp_path, monkeypatch):
    store = Store(Settings(tmp_path, {}))
    run = store.submit("alternates", "sample.txt", b"Public fixture", "txt", "")
    assert store.claim() == run
    first, second = "https://arxiv.org/pdf/2401.00001", "https://arxiv.org/pdf/2401.00001v2"
    work = {"id": f"{run}:paper"}
    calls = []

    class Source:
        def resolve_pdf(self, *_):
            return [first, second]

    def inspect(run, url, research, models, store, questions):
        calls.append((url, tuple(questions)))
        return {"url": url, "page_count": 1, "observations": [],
                "pages": [{"status": "render_failed" if url == first else "oriented"}],
                "unread_reason": "Page unavailable" if url == first else ""}

    monkeypatch.setattr("synovate.reader.read_pdf", inspect)
    result = read_paper(run, work, Source(), None, store, ["first question"])
    assert result["url"] == second and result["alternative_failures"][0]["url"] == first
    assert read_paper(run, work, None, None, store, ["first question"]) == result
    read_paper(run, work, Source(), None, store, ["changed question"])
    assert calls == [(first, ("first question",)), (second, ("first question",)),
                     (first, ("changed question",)), (second, ("changed question",))]


def test_source_citations_preserve_text_boundaries_and_document_access():
    assert not source_passage("adjusted precision", "unadjusted precision was reported")
    assert source_passage("adjusted precision", "the adjusted\nprecision was reported")
    assert source_passage("the table's end timestamp", "the table\u2019s end timestamp")
    assert source_passage("calibration threshold", "cal-\nibration threshold")
    assert source_passage("real-time anomaly", "real-\ntime anomaly")
    work = {"id": "repo", "kind": "repo", "text": "", "version": "commit", "files": [
        {"path": "rust/Cargo.toml", "excerpt": "[package]", "locator": "lines 1–2", "url": "url", "sha": "blob"},
        {"path": "src/main.rs", "excerpt": "fn main() {}", "locator": "lines 1–2", "url": "url", "sha": "source"},
    ]}
    assert [(row["access"], row["version"], row["blob_sha"]) for row in work_evidence([work])] == [
        ("repository_document", "commit", "blob"), ("code_inspected", "commit", "source"),
    ]


def test_clean_digital_prose_skips_crop_cascade_while_visuals_keep_detail(tmp_path, monkeypatch):
    buffer = io.BytesIO()
    canvas = Canvas(buffer)
    canvas.drawString(54, 700, "A " + "clean digital method paragraph describing calibration splits " * 4)
    canvas.showPage()
    canvas.save()
    digital_pdf = buffer.getvalue()
    store = Store(Settings(tmp_path, {}))
    run = store.submit("digital", "test.txt", b"synthetic", "txt", "")
    assert store.claim() == run
    operations = []

    class Source:
        def resolve_pdf(self, *_):
            return ["https://arxiv.org/pdf/2401.00001"]

        def fetch_pdf(self, run, url, file):
            atomic(file, digital_pdf)
            return digest(digital_pdf)

    class Model:
        def direct(self, *args):
            return {"observations": [
                {"page": 1, "section": "Abstract", "description": "Prose summary", "quotation": "", "visual": False, "unknowns": []},
                {"page": 1, "section": "Fig. 1", "description": "System diagram", "quotation": "", "visual": True, "unknowns": []},
            ]}

        def reason(self, run, operation, schema, task, records, **kwargs):
            operations.append((operation, [r["id"] for r in records]))
            return {"confirmed": [], "transcription": {}, "uncertainties": []}

    monkeypatch.setattr("synovate.reader.confirm_observations",
                        lambda *a, **k: (operations.append((a[2], [r["id"] for r in a[5]])) or
                                         {"confirmed": ["0"], "transcription": {}, "uncertainties": []}, "img"))
    manifest = read_paper(run, {"id": f"{run}:work"}, Source(), Model(), store)
    assert len(operations) == 2
    assert operations[0][0].startswith("paper-visual:") and operations[0][1] == ["0"]
    assert operations[1][0].startswith("paper-detail:") and operations[1][1] == ["0"]
    assert manifest["observations"][1]["grounding"] == "visual_relation"


def test_concurrent_read_paper_and_pdf_index_stay_safe(tmp_path, vector_pdf):
    from concurrent.futures import ThreadPoolExecutor

    store = Store(Settings(tmp_path, {}))
    run = store.submit("concurrent", "test.txt", b"synthetic", "txt", "")
    assert store.claim() == run

    class Source:
        def resolve_pdf(self, work_run, work):
            return [f"https://arxiv.org/pdf/{work['id'].split(':')[-1]}"]

        def fetch_pdf(self, work_run, url, file):
            atomic(file, vector_pdf)
            return digest(vector_pdf)

    class Model:
        def direct(self, *args):
            return {"observations": []}

    works = [{"id": f"{run}:w{i}"} for i in range(4)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        manifests = list(pool.map(lambda w: read_paper(run, w, Source(), Model(), store), works))
    assert all(not m["unread_reason"] and len(m["pages"]) == 5 for m in manifests)
    assert len(pdf_text_index(vector_pdf)) == 5


def test_unavailable_first_readme_does_not_skip_repository_inspection(tmp_path, monkeypatch):
    from synovate.research import normalize

    store = Store(Settings(tmp_path, {}))
    run = store.submit("repo", "sample.txt", b"Public fixture", "txt", "")
    assert store.claim() == run
    job = Evaluation(store, run, None)
    works = normalize("github", {"items": [{"full_name": f"public/{name}"} for name in ("one", "two", "three")]})
    job.save("proposal", {"evidence": []})
    job.save("discovery:0", [{"id": "results", "source": "github", "terms": "fixture", "works": works}])
    inspected = []

    def readme(_, work):
        return work if work["title"].endswith("/one") else {**work, "readme": "available"}

    def inspect(_, work, terms):
        inspected.append(work["title"])
        return work

    monkeypatch.setattr(job.research, "readme", readme)
    monkeypatch.setattr(job.research, "inspect_repository", inspect)
    job.acquire({"round": 0})
    assert inspected == ["public/two", "public/three"]
    assert job.get("works:0")["found"] == 3


def test_clean_digital_pdf_uses_text_first_without_rendering_images(tmp_path, monkeypatch):
    buffer = io.BytesIO()
    canvas = Canvas(buffer)
    for p in range(1, 12):
        canvas.drawString(54, 700, f"Page {p}: " + "Causal online threshold calibration using trailing median windows and split validation. " * 3)
        canvas.showPage()
    canvas.save()
    digital_pdf = buffer.getvalue()

    store = Store(Settings(tmp_path, {}))
    run = store.submit("text-first", "test.txt", b"synthetic", "txt", "")
    assert store.claim() == run
    rendered = []
    media = []

    class Source:
        def resolve_pdf(self, *_):
            return ["https://arxiv.org/pdf/2401.99999"]

        def fetch_pdf(self, _, url, file):
            atomic(file, digital_pdf)
            return digest(digital_pdf)

    class Model:
        def direct(self, _, operation, schema, task, medium, payload):
            media.append(medium)
            assert medium == "text"
            return {"observations": [{
                "page": 1,
                "section": "Method",
                "description": "Trailing median calibration",
                "quotation": "Causal online threshold calibration using trailing median windows",
                "visual": False,
                "unknowns": [],
            }]}

    monkeypatch.setattr("synovate.reader.render_page", lambda *a, **k: rendered.append(True) or b"")
    manifest = read_paper(run, {"id": f"{run}:w"}, Source(), Model(), store)
    assert manifest["reading_mode"] == "text_first"
    assert media == ["text"]  # 11 pages fits into 1 text window (<= 12) instead of 2 vision windows
    assert rendered == []
    assert all(p["status"] == "oriented" for p in manifest["pages"])
    assert manifest["observations"][0]["grounding"] == "exact_text"


def test_partial_batch_block_preserves_later_observations_and_reports_unread_pages(tmp_path):
    from synovate.config import Blocked

    buffer = io.BytesIO()
    canvas = Canvas(buffer)
    for p in range(1, 17):
        canvas.drawString(54, 700, f"Decisive quote on page {p}" if p == 16 else f"Sparse p{p}")
        canvas.showPage()
    canvas.save()
    raw = buffer.getvalue()

    store = Store(Settings(tmp_path, {}))
    run = store.submit("partial-merge", "test.txt", b"synthetic", "txt", "")
    assert store.claim() == run

    class Source:
        def resolve_pdf(self, *_):
            return ["https://arxiv.org/pdf/2401.11111"]

        def fetch_pdf(self, _, url, file):
            atomic(file, raw)
            return digest(raw)

    class Model:
        def direct(self, _, operation, schema, task, medium, payload):
            if "11" in task and "16" in task:
                return {"observations": [{
                    "page": 16, "section": "Results", "description": "Late overlap",
                    "quotation": "Decisive quote on page 16", "visual": False, "unknowns": [],
                }]}
            if "6" in task and "11" in task:
                raise Blocked("middle batch quota timeout")
            return {"observations": [{
                "page": 1, "section": "Intro", "description": "Opening note",
                "quotation": "Sparse p1", "visual": False, "unknowns": [],
            }]}

    manifest = read_paper(run, {"id": f"{run}:w"}, Source(), Model(), store)
    assert manifest["termination"] == "partial"
    assert manifest["blocked_units"] and "middle batch quota timeout" in manifest["unread_reason"]
    quotes = [obs["quotation"] for obs in manifest["observations"]]
    assert "Decisive quote on page 16" in quotes
    assert manifest["pages"][15]["status"] == "oriented"


def test_mixed_pdf_routes_digital_and_sparse_pages_separately_with_text_digest(tmp_path, monkeypatch):
    buffer = io.BytesIO()
    canvas = Canvas(buffer)
    for p in range(1, 5):
        if p == 2:
            canvas.drawString(54, 700, "Fig. 2")
            canvas.rect(54, 580, 120, 70)
        else:
            canvas.drawString(54, 700, f"Page {p}: " + "Digital prose describing deterministic calibration bounds and evaluation metrics. " * 3)
        canvas.showPage()
    canvas.save()
    raw = buffer.getvalue()

    store = Store(Settings(tmp_path, {}))
    run = store.submit("mixed", "test.txt", b"synthetic", "txt", "")
    assert store.claim() == run
    rendered_pages = []
    media_seen = []

    real_render = render_page

    def track_render(doc, index, **kwargs):
        rendered_pages.append(index + 1)
        return real_render(doc, index, **kwargs)

    class Source:
        def resolve_pdf(self, *_):
            return ["https://arxiv.org/pdf/2401.22222"]

        def fetch_pdf(self, _, url, file):
            atomic(file, raw)
            return digest(raw)

    class Model:
        def direct(self, _, operation, schema, task, medium, payload):
            media_seen.append(medium)
            if medium == "pdf":
                return {"observations": [{
                    "page": 2, "section": "Architecture", "description": "Pipeline block diagram",
                    "quotation": "", "visual": True, "unknowns": [],
                }]}
            page = 1 if "Original Page 1" in payload else 3
            return {"observations": [{
                "page": page, "section": "Method", "description": "Prose claim",
                "quotation": "Digital prose describing deterministic calibration bounds", "visual": False, "unknowns": [],
            }]}

        def reason(self, run, op, schema, task, records, **kwargs):
            return {"confirmed": ["0"], "transcription": {}, "uncertainties": []}

    monkeypatch.setattr("synovate.reader.render_page", track_render)
    manifest = read_paper(run, {"id": f"{run}:w"}, Source(), Model(), store)
    assert manifest["reading_mode"] == "mixed"
    assert rendered_pages == [2]
    assert set(media_seen) == {"text", "pdf"}
    assert "text_sha256" in manifest["pages"][0] and "image_sha256" not in manifest["pages"][0]
    assert "image_sha256" in manifest["pages"][1]
    ev = work_evidence([{"id": f"{run}:w", "kind": "paper", "text": "", "reading": manifest}])
    assert any(item["access"] == "visual_observation" for item in ev)
    assert any(item["access"] == "full_text" and item.get("text_sha256") for item in ev)
