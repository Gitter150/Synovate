import io

import pypdfium2 as pdfium
import pytest
from pypdf import PdfReader
from reportlab.pdfgen.canvas import Canvas

from synovate.config import Settings
from synovate.intake import prepare, proposal_evidence, validate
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
    work = {"id": "repo", "kind": "repo", "text": "", "version": "commit", "files": [
        {"path": "rust/Cargo.toml", "excerpt": "[package]", "locator": "lines 1–2", "url": "url", "sha": "blob"},
        {"path": "src/main.rs", "excerpt": "fn main() {}", "locator": "lines 1–2", "url": "url", "sha": "source"},
    ]}
    assert [(row["access"], row["version"], row["blob_sha"]) for row in work_evidence([work])] == [
        ("repository_document", "commit", "blob"), ("code_inspected", "commit", "source"),
    ]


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
