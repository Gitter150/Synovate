"""Derive student artifacts from three explicitly delimited source sections."""

import hashlib
import html
import json
import re
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

from pypdf import PdfReader
from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import Flowable, PageBreak, Paragraph, SimpleDocTemplate

ROOT = Path(__file__).resolve().parents[1]
CASES = ROOT / "benchmarks" / "inputs"
EVALUATOR = ROOT / "benchmarks" / "evaluator"
KEY = r"^\\# PART 2"
SOURCES = {
    "kim": "https://arxiv.org/html/2109.05257v2",
    "tatbul": "https://arxiv.org/abs/1803.03639",
    "huet": "https://doi.org/10.1145/3534678.3539339",
    "affiliation": "https://github.com/ahstat/affiliation-metrics-py",
    "nab": "https://arxiv.org/abs/1510.03336",
    "nab-data": "https://github.com/numenta/NAB/blob/master/data/README.md",
    "tiny": "https://github.com/DanielCuevas1208/tiny-anomaly-lab",
}
CITATIONS = {
    33: ["kim"],
    37: ["tatbul", "huet"],
    41: ["nab"],
    45: ["tiny"],
    139: ["affiliation"],
    179: ["kim"],
    183: ["tatbul"],
    187: ["huet"],
    191: ["nab"],
    195: [],
    231: ["kim", "huet", "tatbul"],
    235: ["nab"],
    315: ["nab-data"],
    323: ["affiliation"],
    363: ["kim"],
    367: ["huet"],
    371: ["tatbul"],
    375: ["nab"],
    411: ["kim"],
    415: ["tatbul", "huet"],
    419: ["nab"],
    499: ["nab-data"],
    519: ["affiliation"],
    551: ["kim"],
    555: ["tatbul"],
    559: ["huet"],
    563: ["nab"],
}
WRONG = re.compile(
    r"\[[^\]]+\]\(https://[^)]*(?:RishabhPande|DAMP|2604\.02445|akshay-birla-03|3799830)[^)]*\)"
)
FIGURES = [
    [
        ["Series + manifest", "Chronological split", "Label-free scorers", "Raw scores"],
        ["Raw scores", "Calibrated predictions", "Metric engine", "Tables, plots and report"],
        ["Evaluation labels", "Metric engine"],
        ["Raw scores + evaluation labels", "Separate oracle threshold analysis"],
    ],
    [
        ["CSV series", "Chronological preparation", "Detector scores"],
        ["Evaluation labels + detector scores", "F1 threshold search", "Selected predictions"],
        [
            "Selected predictions",
            "Pointwise / adjusted / affiliation",
            "Dashboard + ranked recommendation",
        ],
    ],
    [
        ["Incoming observations", "Causal scorer", "Candidate alert"],
        [
            "Candidate alert + annotated incident boundaries",
            "Interval lookup",
            "Full-interval expansion",
        ],
        ["Full-interval expansion", "Final incident mask", "Operator view"],
        ["Final incident mask", "Evaluation and export"],
    ],
]
EXPECTED = [
    {
        "verdict": "acceptable",
        "findings": [
            "Label-free prediction is separated from the oracle diagnostic.",
            "Attributed replication and integration can be educationally defensible.",
            "Controls and conformance checks are planned. Accuracy remains unmeasured.",
        ],
    },
    {
        "verdict": "needs_revision",
        "findings": [
            "Test labels select thresholds by maximizing F1.",
            "Deployment validation needs separate calibration and held-out evaluation.",
            "The comparative workbench can survive the correction.",
        ],
    },
    {
        "verdict": "unacceptable",
        "findings": [
            "Actual incident boundaries construct predictions in the claimed online path.",
            "The central inference dependency requires replacement or a redefined task.",
        ],
    },
]


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def clean(line, number):
    line = re.sub(r"\\([#*_[\]~.\-])", r"\1", html.unescape(line)).strip()
    if number in CITATIONS:
        line, count = WRONG.subn("", line)
        if count != 1:
            raise ValueError(f"Source citation drift at line {number}")
        line += "".join(f" [{name}]({SOURCES[name]})" for name in CITATIONS[number])
    if number == 195:
        line = line.replace("Cuevas, D.", "DanielCuevas1208")
    return re.sub(r"\[,\s*[^\]]+\]", "", line).strip()


class Diagram(Flowable):
    def __init__(self, rows):
        super().__init__()
        self.rows = rows
        self.height = 27 * len(rows) + 13

    def wrap(self, width, available):
        self.width = width
        return width, self.height

    def draw(self):
        canvas = self.canv
        style = ParagraphStyle(
            "node",
            fontName="Helvetica-Bold",
            fontSize=9,
            leading=10,
            alignment=1,
            textColor=colors.HexColor("#183e32"),
        )
        for index, row in enumerate(self.rows):
            width = (self.width - 18 * (len(row) - 1)) / len(row)
            y = self.height - (index + 1) * 27
            for col, label in enumerate(row):
                x = col * (width + 18)
                canvas.setFillColor(colors.HexColor("#edf3ef"))
                canvas.setStrokeColor(colors.HexColor("#75988a"))
                canvas.roundRect(x, y, width, 24, 4, fill=1)
                paragraph = Paragraph(escape(label), style)
                _, height = paragraph.wrap(width - 8, 24)
                if height > 22:
                    raise ValueError(f"Diagram node overflow: {label}")
                paragraph.drawOn(canvas, x + 4, y + (24 - height) / 2)
                if col > 0:
                    center = y + 12
                    canvas.line(x - 17, center, x - 2, center)
                    canvas.line(x - 6, center + 3, x - 2, center)
                    canvas.line(x - 6, center - 3, x - 2, center)


def markup(line):
    links = []

    def replace(match):
        label, url = match.groups()
        links.append(f'<link href={quoteattr(url)} color="#205f49">[{escape(label)}]</link>')
        return f" LINKMARK{len(links) - 1}END "

    text = re.sub(r"\[([^\]]+)\]\((https://[^)]+)\)", replace, line)
    text = re.sub(r"\\+\(([^)]*?)\\+\)", r"\1", text)
    text = escape(text).replace("**", "").replace("`", "")
    text = re.sub(r"(?<!\w)\*([^*]+)\*", r"<i>\1</i>", text)
    for i, link in enumerate(links):
        text = text.replace(f" LINKMARK{i}END ", link)
    return text


def generate_pdf(path, lines, diagram, balance):
    styles = {
        "h": ParagraphStyle(
            "heading",
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=13,
            spaceBefore=6,
            spaceAfter=3,
            keepWithNext=True,
        ),
        "title": ParagraphStyle(
            "title", fontName="Helvetica-Bold", fontSize=16, leading=18, spaceAfter=8
        ),
        "p": ParagraphStyle("body", fontSize=10.3, leading=13.2, spaceAfter=5),
    }
    story = []
    block = False
    title = False
    for line in lines:
        if line.startswith("```"):
            block = not block
            if block:
                story.append(Diagram(diagram))
            continue
        if block or not line or line in ("---", "***", "Diagram specification:"):
            continue
        if line.startswith("###"):
            content = line.removeprefix("###").strip()
            if content == "Title and problem statement":
                title = True
                continue
            if balance and content == "Evaluation plan":
                story.append(PageBreak())
            key = "h"
        else:
            content = line
            key = "title" if title else "p"
            title = False
        story.append(Paragraph(markup(content), styles[key]))

    def number(canvas, document):
        canvas.setFont("Helvetica", 9)
        canvas.drawRightString(document.pagesize[0] - 42, 22, str(document.page))

    SimpleDocTemplate(
        str(path), leftMargin=42, rightMargin=42, topMargin=34, bottomMargin=34, invariant=1
    ).build(story, onFirstPage=number, onLaterPages=number)
    count = len(PdfReader(path).pages)
    if not 1 <= count <= 3:
        raise ValueError(f"{path.name} spans {count} pages")
    return count


def main():
    source = ROOT / "perplexity_response_2.md"
    dossier = ROOT / "perplexity_response_1.md"
    raw = source.read_text(encoding="utf-8-sig")
    lines = raw.splitlines()
    boundaries = [index for index, line in enumerate(lines) if re.fullmatch(r"\\## CASE-[ABC]", line)]
    private = next(index for index, line in enumerate(lines) if re.match(KEY, line))
    assert len(boundaries) == 3 and max(boundaries) < private
    CASES.mkdir(parents=True, exist_ok=True)
    EVALUATOR.mkdir(parents=True, exist_ok=True)
    entries = []
    for i, (start, end) in enumerate(zip(boundaries, boundaries[1:] + [private], strict=True)):
        base = f"synopsis-{i + 1:02d}"
        content = [clean(lines[index], index + 1) for index in range(start + 1, end)]
        while content and content[-1] in ("", "---", "***"):
            content.pop()
        md = CASES / f"{base}.md"
        md.write_text(
            re.sub(r"\n{3,}", "\n\n", "\n".join(content).strip()) + "\n", encoding="utf-8", newline="\n"
        )
        pdf = CASES / f"{base}.pdf"
        pages = generate_pdf(pdf, content, FIGURES[i], balance=i != 1)
        entries.append(
            {
                "input": pdf.name,
                "sha256": sha(pdf),
                "pages": pages,
                "text_fixture": md.name,
                "text_sha256": sha(md),
                "source_lines": [start + 2, end],
                "reference_judgment": EXPECTED[i],
            }
        )
    (EVALUATOR / "perplexity-answer-key.md").write_text(
        "\n".join(lines[private:]) + "\n", encoding="utf-8"
    )
    manifest = {
        "version": 1,
        "rubric_version": "1",
        "curated": "2026-11-21",
        "source_hashes": {source.name: sha(source), dossier.name: sha(dossier)},
        "dossier_location": "../../perplexity_response_1.md",
        "citation_anchors": SOURCES,
        "citation_change_lines": CITATIONS,
        "reference_source_review": "Prior primary-source checks recorded in IMPLEMENTATION_GUIDE.md on 2026-11-21",
        "cases": entries,
    }
    (EVALUATOR / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
