import io
import json
import re
from xml.sax.saxutils import escape, quoteattr

from docx import Document
from docx.opc.constants import RELATIONSHIP_TYPE
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle

from .assessment import RUBRIC
from .config import Blocked
from .guidance import assessment_interruption, report_guidance
from .research import https
from .storage import atomic, digest

VERDICTS = {
    "acceptable": "Acceptable",
    "needs_revision": "Needs revision",
    "unacceptable": "Major redesign required",
    None: "Evaluation incomplete",
}
TABLE_HEADER = ("Proposal claim", "Related work", "Finding and evidence")
TABLE_WIDTHS = (0.27, 0.26, 0.47)


def clean_text(text):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", " ", text)


def sections(report):
    rubric = report.get("rubric") or RUBRIC
    proposal = report.get("proposal") or {}
    review = report.get("review") or {}
    works = {item["id"]: item for item in report["works"]}
    claims = {item["id"]: item for item in report["proposal_evidence"]}
    evidence = {item["id"]: (i, item) for i, item in enumerate(report["evidence"], 1)}
    guidance = report_guidance(report)

    def refs(ids):
        return " ".join(
            f"[{evidence[key][0]}]"
            if key in evidence
            else f"[Synopsis {'page' if claims[key]['medium'] == 'pdf' else 'line'} {claims[key]['locator']}]"
            for key in ids
            if key in evidence or key in claims
        )

    yield "h", VERDICTS[review.get("verdict")], ""
    interruption = assessment_interruption(report)
    if interruption.get("incomplete_reason") == "operational":
        yield "p", "The workflow could not finish a required verification. " + interruption["incomplete_detail"], ""
    yield "p", review.get("reason", report.get("issue") or "Assessment was interrupted."), ""
    if report["demo"]:
        yield "p", "Offline demonstration · synthetic source records and scripted reasoning.", ""
    yield (
        "p",
        f"Evaluation {report['id']} · Report v{report['version']} · Rubric v{rubric['version']}",
        "",
    )
    yield "h", "Academic improvement suggestions", ""
    for action in guidance["academic_actions"]:
        yield "p", f"{rubric['criteria'][action['criterion']]} · {action['change']} {refs(action['evidence'])}", ""
        yield "p", action["reason"], ""
    if not guidance["academic_actions"]:
        yield "p", ("No changes are required by the rubric." if review.get("verdict") == "acceptable"
                    else "No confirmed repair is available."), ""
    yield "h", "Novelty recommendations", ""
    for idea in [*guidance["ideas"], *filter(None, [guidance["investigation"]])]:
        yield "p", f"{idea['change']} · Originality unverified {refs(idea['evidence'])}", ""
        yield "p", idea["mechanism"], ""
        yield "p", idea["experiment"], ""
    if not guidance["ideas"] and not guidance["investigation"] and not guidance["screened_recommendations"]:
        yield "p", ("No novelty change is required for this verdict." if review.get("verdict") == "acceptable"
                    else "The evidence review did not identify a grounded novelty direction."), ""
    for item in guidance["screened_recommendations"]:
        yield "p", f"{item['priority'].replace('_', ' ').title()} · {item['change']}", ""
        for field, label in (
            ("mechanism", "Mechanism"), ("motivation", "Motivation"), ("distinction", "Prior-art distinction"),
            ("baseline", "Baseline"), ("data", "Data plan"), ("metrics", "Metrics"), ("experiment", "Experiment"),
            ("resources", "Resources"), ("success", "Success criterion"), ("failure", "Failure condition"),
        ):
            yield "p", f"{label} · {item[field]}", ""
        yield "p", f"Prior-art status · {item['status'].replace('_', ' ')} {refs(item['evidence'])}", ""
        for key in item["related"]:
            if key in works:
                yield "p", works[key]["title"], works[key]["url"]
    if proposal:
        yield "h", "Proposal interpretation", ""
        yield "p", proposal["summary"], ""
        for item in claims.values():
            if item["kind"] == "source text":
                continue
            unit = "page" if item["medium"] == "pdf" else "line"
            yield "p", f"{item['kind'].title()} · {unit} {item['locator']} · {item['text']}", ""
            if item.get("details"):
                details = item["details"]
                yield "p", " · ".join(details["labels"] + details["edges"] + details["uncertainty"]), ""
        for item in proposal["contradictions"] + proposal["unknowns"]:
            yield "p", item, ""
    if guidance["cited_repositories"]:
        yield "h", "Repositories cited by the synopsis", ""
        for citation in guidance["cited_repositories"]:
            work = works[citation["work"]]
            yield "p", f"{work['title']} {refs(citation['evidence'])}", work["url"]
    for heading, comparisons in (
        ("Evidence-backed claim comparisons", [c for c in report["comparisons"] if c["relationship"] != "unknown"]),
        ("Unresolved claim comparisons", [c for c in report["comparisons"] if c["relationship"] == "unknown"]),
    ):
        if not comparisons:
            continue
        yield "h", heading, ""
        yield (
            "table",
            [
                (
                    claims[c["claim"]]["text"],
                    works[c["work"]]["title"],
                    "\n".join(
                        [
                            c["relationship"].replace("_", " ").title(),
                            f"{c['reason']} {refs(c['evidence'])}",
                            *c["uncertainty"],
                        ]
                    ),
                )
                for c in comparisons
            ],
            "",
        )
    if not report["comparisons"]:
        yield "p", "No claim comparisons are available.", ""
    if review:
        yield "h", "Academic assessment", ""
        qualified = {item["id"]: item["evidence"] for item in report["assertions"] if item.get("qualified")}
        for key, label in (
            ("originality", "Scientific originality"),
            ("engineering", "Engineering differentiation"),
            ("education", "Educational merit"),
        ):
            citation = refs(qualified.get(f"{report['id']}:{key}", []))
            yield "p", f"{label} · {review[key]} {citation}".rstrip(), ""
        for finding in review["judgments"]:
            criterion = rubric["criteria"][finding["criterion"]]
            yield "p", f"{criterion} · {finding['assessment'].replace('_', ' ')}", ""
            for detail in (finding, *finding.get("additional_defects", [])):
                yield "p", f"{detail['reason']} {refs(detail['evidence'])}", ""
                if repair := detail.get("repair_argument"):
                    yield "p", f"Proposed repair · {repair.get('repair', '')} {repair.get('core_effect', '')}".rstrip(), ""
            for assumption in finding["assumptions"]:
                yield "p", f"Assumption or missing information · {assumption}", ""
    for gap in report["gaps"]:
        yield "p", f"Question raised in comparison · {gap}", ""
    yield "h", "Search scope and limitations", ""
    for issue in report["limitations"] + review.get("unresolved", []):
        yield "p", issue, ""
    for work in works.values():
        if work.get("reading"):
            pages = work["reading"].get("pages", [])
            oriented = sum(page["status"] == "oriented" for page in pages)
            yield "p", f"{work['title']} · {oriented} of {len(pages)} pages oriented.", ""
            yield "p", work["reading"].get("unread_reason", ""), ""
            if supplement := work["reading"].get("supplement"):
                inspected = sum(page["status"] == "oriented" for page in supplement.get("pages", []))
                yield "p", f"Supplementary PDF · {inspected} page(s) inspected", supplement["url"]
                yield "p", supplement["unread_reason"], ""
        if work.get("acquisition_error"):
            yield "p", f"{work['title']} · {work['acquisition_error']}", ""
    for attempt in report["searches"]:
        result = f"{attempt['count']} found" if attempt["status"] == "success" else attempt["error"]
        capped = " · result cap reached" if attempt["truncated"] else ""
        yield (
            "p",
            f"{attempt['source']} · {attempt['purpose'].split(':')[0]} · {attempt['terms']} · {result}{capped}",
            "",
        )
    yield "h", "Evidence and bibliography", ""
    for i, item in evidence.values():
        work = works[item["work"]]
        yield (
            "p",
            f"[{i}] {work['title']} · {item['locator']} · {item['access'].replace('_', ' ')}",
            item["url"],
        )
        yield "p", item["passage"], ""
        if item.get("version"):
            yield "p", f"Source version · {item['version']}", ""


def link_docx(paragraph, label, url):
    relation = paragraph.part.relate_to(url, RELATIONSHIP_TYPE.HYPERLINK, is_external=True)
    link = OxmlElement("w:hyperlink")
    link.set(qn("r:id"), relation)
    run = OxmlElement("w:r")
    properties = OxmlElement("w:rPr")
    style = OxmlElement("w:rStyle")
    style.set(qn("w:val"), "Hyperlink")
    properties.append(style)
    text = OxmlElement("w:t")
    text.text = label
    run.extend((properties, text))
    link.append(run)
    paragraph._p.append(link)


def word(title, content):
    document = Document()
    section = document.sections[0]
    section.left_margin = section.right_margin = Inches(0.84)
    normal = document.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.font.color.rgb = RGBColor.from_string("273932")
    normal.paragraph_format.space_after = Pt(6)
    document.add_heading(clean_text(title), 0)
    footer = section.footer.paragraphs[0]
    footer.add_run("Synovate  /  ")
    page = OxmlElement("w:fldSimple")
    page.set(qn("w:instr"), "PAGE")
    footer._p.append(page)
    for style, label, url in content:
        if style == "table":
            table = document.add_table(rows=0, cols=3)
            table.autofit = False
            table.style = "Light Shading Accent 1"
            for column, fraction in zip(table.columns, TABLE_WIDTHS, strict=True):
                column.width = int(
                    (section.page_width - section.left_margin - section.right_margin) * fraction
                )
            for index, values in enumerate([TABLE_HEADER, *label]):
                row = table.add_row()
                if index == 0:
                    row._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
                for cell, text in zip(row.cells, values, strict=True):
                    cell.text = clean_text(text)
        elif style == "h":
            document.add_heading(clean_text(label), level=1)
        elif https(url):
            link_docx(document.add_paragraph(), clean_text(label), url)
        elif label:
            document.add_paragraph(clean_text(label))
    output = io.BytesIO()
    document.save(output)
    return output.getvalue()


def pdf(title, content):
    output = io.BytesIO()
    style = getSampleStyleSheet()
    style["BodyText"].fontSize = 9.8
    style["BodyText"].leading = 14
    style["Heading2"].textColor = colors.HexColor("#215647")
    story = [Paragraph(escape(clean_text(title)), style["Title"]), Spacer(1, 11)]
    for kind, label, url in content:
        if not label:
            continue
        if kind == "table":
            rows = [
                [
                    Paragraph(escape(clean_text(text)).replace("\n", "<br/>"), style["BodyText"])
                    for text in row
                ]
                for row in [TABLE_HEADER, *label]
            ]
            table = LongTable(
                rows,
                colWidths=[490 * width for width in TABLE_WIDTHS],
                repeatRows=1,
                splitInRow=1,
                hAlign="LEFT",
            )
            table.setStyle(
                TableStyle(
                    [
                        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e9f2ec")),
                        ("LINEBELOW", (0, 0), (-1, -1), 0.3, colors.HexColor("#baccc0")),
                        ("VALIGN", (0, 0), (-1, -1), "TOP"),
                        ("TOPPADDING", (0, 0), (-1, -1), 7),
                        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
                    ]
                )
            )
            story.append(table)
            continue
        body = escape(clean_text(label)).replace("\n", "<br/>")
        if https(url):
            body = f'<link href={quoteattr(url)} color="#215647">{body}</link>'
        story.append(Paragraph(body, style["Heading2" if kind == "h" else "BodyText"]))

    def footer(canvas, document):
        canvas.setFillColor(colors.HexColor("#526660"))
        canvas.setFont("Helvetica", 8)
        canvas.drawString(53, 36, "SYNOVATE   /   EVALUATION REPORT")
        canvas.drawRightString(document.pagesize[0] - 53, 36, str(document.page))

    SimpleDocTemplate(output, leftMargin=53, rightMargin=53, title=title, author="Synovate").build(
        story,
        onFirstPage=footer,
        onLaterPages=footer,
    )
    return output.getvalue()


def read_artifact(store, evaluation, extension):
    with store.db() as db:
        record = db.execute(
            "SELECT size,sha256 FROM artifacts WHERE evaluation=? AND format=?", (evaluation, extension)
        ).fetchone()
    if record:
        file = store.directory(evaluation) / f"report.{extension}"
        if file.is_file():
            raw = file.read_bytes()
            if len(raw) == record["size"] and digest(raw) == record["sha256"]:
                return raw
    return None


def render(store, evaluation, report):
    directory = store.directory(evaluation)
    content = list(sections(report))
    for extension, renderer in (("docx", word), ("pdf", pdf)):
        if read_artifact(store, evaluation, extension) is not None:
            continue
        try:
            raw = renderer(report["title"], content)
            if extension == "docx":
                Document(io.BytesIO(raw))
            elif not len(PdfReader(io.BytesIO(raw)).pages):
                raise ValueError
            atomic(directory / f"report.{extension}", raw)
            with store.db(True) as db:
                db.execute(
                    "INSERT OR REPLACE INTO artifacts VALUES(?,?,?,?)",
                    (evaluation, extension, digest(raw), len(raw)),
                )
        except (OSError, ValueError, TypeError):
            raise Blocked(
                f"The {extension.upper()} report could not be rendered. Resume to retry delivery."
            ) from None


def write_manifest(store, evaluation, report):
    path = store.directory(evaluation) / "report.json"
    raw = json.dumps(report, ensure_ascii=False, indent=2).encode()
    if path.exists() and path.read_bytes() != raw:
        raise Blocked("The immutable report manifest differs from the committed result.")
    atomic(path, raw)
