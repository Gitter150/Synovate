import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import zipfile
from pathlib import Path

import pypdfium2 as pdfium
from defusedxml.ElementTree import fromstring
from pypdf import PdfReader

from .config import MAX_PAGES, MAX_TEXT, MAX_UPLOAD, Blocked
from .storage import digest

PDFIUM_LOCK = threading.RLock()

MIMES = {
    "pdf": {"application/pdf"},
    "docx": {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
    "txt": {"text/plain"},
    "md": {"text/markdown", "text/plain"},
}
EVALUATOR_HEADING = re.compile(
    r"(?im)^\s*(?:\\?#{1,6}\s*)?PART\s+2\s*[\u2013\u2014-]\s*PRIVATE\s+EVALUATOR\s+ANSWER\s+KEY\b"
)
EVALUATOR_MESSAGE = "Choose the student-only synopsis. This document includes the evaluator key."


def pdf_manifest(raw):
    reader = PdfReader(io.BytesIO(raw), strict=True)
    if reader.is_encrypted or not 1 <= len(reader.pages) <= MAX_PAGES:
        raise ValueError(f"Use an unencrypted PDF of one to {MAX_PAGES} pages.")
    root = reader.trailer["/Root"]
    if any(key in root for key in ("/OpenAction", "/AA", "/AcroForm")):
        raise ValueError("Remove PDF actions or interactive forms before uploading.")
    names = root.get("/Names")
    if names and any(key in names.get_object() for key in ("/JavaScript", "/EmbeddedFiles")):
        raise ValueError("Remove PDF scripts and attachments before uploading.")
    for page in reader.pages:
        if page.get("/AA") or not all(
            0 < float(n) <= 3000 for n in (page.mediabox.width, page.mediabox.height)
        ):
            raise ValueError("The PDF has unsupported page actions or dimensions.")
        for annotation in page.get("/Annots", []):
            item = annotation.get_object()
            action = item.get("/A")
            if (
                item.get("/AA")
                or item.get("/Subtype") in ("/FileAttachment", "/RichMedia", "/Screen")
                or (action and action.get_object().get("/S") not in ("/URI", "/GoTo"))
            ):
                raise ValueError("Remove active PDF annotations before uploading.")
    return [
        {"page": index, "document_sha256": digest(raw), "status": "validated"}
        for index in range(1, len(reader.pages) + 1)
    ]


def pdf_citation_links(raw):
    reader = PdfReader(io.BytesIO(raw), strict=True)
    links = []
    for page in reader.pages:
        for annotation in page.get("/Annots", []):
            action = annotation.get_object().get("/A")
            if action:
                action = action.get_object()
                uri = action.get("/URI")
                if action.get("/S") == "/URI" and isinstance(uri, str):
                    links.append(uri)
    return list(dict.fromkeys(links))


def validate(filename, raw, mime=None):
    filename = filename.replace("\\", "/").rsplit("/", 1)[-1]
    filename = re.sub(r"[\x00-\x1f\x7f]", "", filename)
    extension = Path(filename).suffix.lower().lstrip(".")
    if extension not in MIMES:
        raise ValueError("Choose a PDF, DOCX, TXT, or Markdown synopsis.")
    if mime and mime.split(";")[0] not in MIMES[extension] | {"application/octet-stream", ""}:
        raise ValueError("The file type does not match its extension.")
    if not 0 < len(raw) <= MAX_UPLOAD:
        raise ValueError("Choose a non-empty file up to 8 MB.")
    try:
        if extension == "pdf":
            if not raw.startswith(b"%PDF-"):
                raise ValueError("The file is not a valid PDF.")
            pdf_manifest(raw)
        elif extension == "docx":
            with zipfile.ZipFile(io.BytesIO(raw)) as archive:
                entries = archive.infolist()
                names = {item.filename for item in entries}
                if len(entries) > 500 or sum(i.file_size for i in entries) > 24 * 1024 * 1024:
                    raise ValueError("The DOCX archive is too large when expanded.")
                if {"[Content_Types].xml", "word/document.xml"} - names:
                    raise ValueError("The DOCX document parts are missing.")
                for name in names:
                    lower = name.lower()
                    if any(
                        part in lower for part in ("vbaproject", "activex", "embeddings", "../", "\\")
                    ):
                        raise ValueError("Remove embedded or active content before uploading.")
                    if lower.endswith((".xml", ".rels")):
                        root = fromstring(archive.read(name))
                        for item in root.iter():
                            if item.tag.endswith("}altChunk"):
                                raise ValueError("Remove embedded document imports before uploading.")
                            if item.get("TargetMode") == "External" and not item.get(
                                "Type", ""
                            ).endswith("/hyperlink"):
                                raise ValueError(
                                    "Remove external document relationships before uploading."
                                )
                            if item.tag.endswith(("}instrText", "}fldSimple")):
                                field = (item.text or "") + "".join(item.attrib.values())
                                if re.search(
                                    r"\b(?:INCLUDETEXT|INCLUDEPICTURE|DDE|LINK|DATABASE)\b", field, re.I
                                ):
                                    raise ValueError("Remove external document fields before uploading.")
        else:
            body = raw.decode("utf-8-sig")
            if not body.strip() or "\0" in body or len(body) > MAX_TEXT:
                raise ValueError(f"Use non-empty UTF-8 text with at most {MAX_TEXT:,} characters.")
            if EVALUATOR_HEADING.search(body):
                raise ValueError(EVALUATOR_MESSAGE)
    except UnicodeError:
        raise ValueError("Save text documents as UTF-8.") from None
    except (ValueError,):
        raise
    except Exception:
        raise ValueError("The upload is malformed or cannot be validated.") from None
    return filename[:200], extension


def validate_upload(filename, raw, mime=None):
    suffix = Path(filename.replace("\\", "/")).suffix.lower()
    if suffix not in (".pdf", ".docx"):
        return validate(filename, raw, mime)
    if not 0 < len(raw) <= MAX_UPLOAD:
        raise ValueError("Choose a non-empty file up to 8 MB.")
    if len(filename) > 512 or "\0" in filename:
        raise ValueError("The filename is too long or invalid.")
    try:
        parsed = subprocess.run(
            [sys.executable, "-m", "synovate.intake", filename, (mime or "")[:120]],
            input=raw,
            capture_output=True,
            timeout=12,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        result = json.loads(parsed.stdout)
    except subprocess.TimeoutExpired:
        raise ValueError("The document took too long to validate. Try a simpler PDF or DOCX.") from None
    except (OSError, ValueError):
        raise ValueError("The document could not be validated.") from None
    if parsed.returncode:
        raise ValueError(result["error"])
    return result["filename"], result["extension"]


def converter(settings):
    return shutil.which(settings.get("SYNOVATE_SOFFICE", "soffice")) or shutil.which(
        r"C:\Program Files\LibreOffice\program\soffice.exe"
    )


def prepare(store, row):
    raw = store.input(row)
    extension = row["extension"]
    if extension in ("txt", "md"):
        lines = raw.decode("utf-8-sig").splitlines()
        return "text", "\n".join(f"{i}: {line}" for i, line in enumerate(lines, 1)), lines
    if extension == "docx":
        exe = converter(store.settings)
        if not exe:
            raise Blocked(
                "DOCX intake needs LibreOffice. Install it or submit the same document as PDF.",
                "needs_input",
            )
        with tempfile.TemporaryDirectory(prefix="synovate-") as directory:
            base = Path(directory)
            source = base / "synopsis.docx"
            source.write_bytes(raw)
            try:
                subprocess.run(
                    [
                        exe,
                        f"-env:UserInstallation={(base / 'profile').as_uri()}",
                        "--headless",
                        "--convert-to",
                        "pdf",
                        "--outdir",
                        str(base),
                        str(source),
                    ],
                    check=True,
                    timeout=45,
                    capture_output=True,
                )
                rendered = base / "synopsis.pdf"
                if not 0 < rendered.stat().st_size <= MAX_UPLOAD:
                    raise ValueError
                raw = rendered.read_bytes()
            except (OSError, ValueError, subprocess.SubprocessError):
                raise Blocked(
                    "DOCX conversion failed. Check LibreOffice or submit a PDF.", "needs_input"
                ) from None
    try:
        manifest = pdf_manifest(raw)
    except Exception:
        raise Blocked(
            "Use a readable, unencrypted synopsis of up to three pages.", "needs_input"
        ) from None
    return "pdf", raw, manifest


def pdf_text_index(raw):
    result = {}
    try:
        with PDFIUM_LOCK:
            document = pdfium.PdfDocument(raw)
            try:
                for index in range(len(document)):
                    page = document[index]
                    try:
                        text = page.get_textpage()
                        try:
                            result[index + 1] = text.get_text_range()
                        finally:
                            text.close()
                    finally:
                        page.close()
            finally:
                document.close()
    except (ValueError, RuntimeError, pdfium.PdfiumError):
        # Indexing is supplemental. Native PDF remains the primary model input.
        pass
    return result


def synopsis_text_evidence(evaluation, medium, indexed_text):
    records = []
    for locator, original in indexed_text.items():
        original = " ".join(original.split())
        if not original:
            continue
        encoded = original.encode("utf-8")
        offset = 0
        part = 1
        while offset < len(encoded):
            prefix = encoded[offset : offset + 4500].decode("utf-8", errors="ignore")
            boundary = prefix.rfind(" ") if offset + 4500 < len(encoded) else len(prefix)
            if boundary < 500:
                boundary = len(prefix)
            passage = prefix[:boundary]
            offset += len(passage.encode("utf-8"))
            if encoded[offset : offset + 1] == b" ":
                offset += 1
            suffix = "" if part == 1 else f".{part}"
            records.append({
                "id": f"{evaluation}:T{locator}{suffix}",
                "text": "Original synopsis text",
                "locator": locator,
                "medium": medium,
                "access": "verified_passage",
                "grounding": "exact_text",
                "kind": "source text",
                "passage": passage,
                "part": part,
                "truncated": False,
            })
            part += 1
    return records


def proposal_evidence(proposal, medium, locators, evaluation, page_text=None):
    output = []
    for index, claim in enumerate(proposal["claims"], 1):
        locator = claim["locator"]
        if locator > len(locators):
            raise Blocked("An intake claim pointed outside the submitted synopsis.")
        source = (
            " ".join(locators[locator - 1 : locator + 4])
            if medium == "text"
            else (page_text or {}).get(locator, "")
        )
        quotation = " ".join(claim["passage"].split())
        first_line_length = len(" ".join(locators[locator - 1].split())) if medium == "text" else None
        matched = False
        if quotation:
            # A quotation can span lines, but its first character belongs to the cited line.
            start = r"(?<!\w)" if quotation[0].isalnum() else ""
            end = r"(?!\w)" if quotation[-1].isalnum() else ""
            matches = re.finditer(start + re.escape(quotation) + end, " ".join(source.split()))
            matched = any(first_line_length is None or match.start() < first_line_length for match in matches)
        output.append(
            dict(
                id=f"{evaluation}:S{index}",
                text=claim["text"],
                locator=locator,
                access="verified_passage" if matched else "model_observation",
                passage=claim["passage"] if matched else "",
                kind=claim["kind"],
                origin=claim["origin"],
                medium=medium,
            )
        )
    for section in proposal["sections"]:
        if section["locator"] > len(locators):
            raise Blocked("An intake section pointed outside the submitted synopsis.")
    for index, visual in enumerate(proposal["visuals"], 1):
        page = visual["page"]
        if medium != "pdf" or page > len(locators):
            raise Blocked("An intake observation pointed outside the submitted PDF.")
        output.append(
            dict(
                id=f"{evaluation}:V{index}",
                text=visual["description"],
                locator=page,
                access="visual_observation",
                passage="",
                kind=visual["kind"],
                origin="observed",
                medium=medium,
                **locators[page - 1],
                details=visual,
            )
        )
    return output


if __name__ == "__main__":
    try:
        name, kind = validate(sys.argv[1], sys.stdin.buffer.read(MAX_UPLOAD + 1), sys.argv[2])
        print(json.dumps({"filename": name, "extension": kind}))
    except ValueError as error:
        print(json.dumps({"error": str(error)}))
        raise SystemExit(1) from None
