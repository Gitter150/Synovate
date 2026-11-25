import io

from docx import Document
from docx.oxml.ns import qn
from pypdf import PdfReader

from synovate.reporting import pdf, word


def test_long_comparison_table_and_bibliography():
    title = "Evidence review with a long project title"
    source = "https://arxiv.org/abs/2206.13167"
    content = [
        ("h", "Claim comparisons", ""),
        (
            "table",
            [
                (
                    "A proposal to study a time-aware scheduling policy. " * 8,
                    "An extended source title with a method and reader context. " * 5,
                    "Documented responsibilities and tradeoffs are summarized for the comparison. " * 15,
                )
                for _ in range(12)
            ],
            "",
        ),
        ("h", "Evidence and bibliography", ""),
        ("p", "Local evaluation reference", source),
    ]
    docx = Document(io.BytesIO(word(title, content)))
    assert len(docx.tables[0].rows) == 13
    assert docx.tables[0].rows[0]._tr.find(".//" + qn("w:tblHeader")) is not None
    assert any(rel.target_ref == source for rel in docx.part.rels.values() if rel.is_external)
    report = PdfReader(io.BytesIO(pdf(title, content)))
    assert len(report.pages) >= 3
    assert sum("Proposal claim" in page.extract_text() for page in report.pages) >= 2
    assert any(
        ref.get_object().get("/A", {}).get("/URI") == source
        for page in report.pages
        for ref in page.get("/Annots", [])
    )


def test_export_uses_the_saved_rubric_version_for_historical_reports():
    from synovate.reporting import sections
    report = {"id": "historical", "version": 1, "demo": False, "proposal": None,
              "rubric": {"version": "historical-1", "criteria": {}}, "works": [], "proposal_evidence": [],
              "evidence": [], "comparisons": [], "assertions": [], "recommendations": [], "gaps": [],
              "limitations": [], "searches": []}
    text = " ".join(label for kind, label, _ in sections(report) if kind != "table")
    assert "Rubric vhistorical-1" in text
