import io
import re
import threading
from concurrent.futures import ThreadPoolExecutor

import pypdfium2 as pdfium
from pydantic import Field
from pypdf import PdfReader, PdfWriter
from pypdf.errors import PdfReadError

from .config import Blocked
from .domain import Detail, Notes, Record, VisualCheck
from .intake import PDFIUM_LOCK
from .storage import digest, fingerprint

REPOSITORY_MANIFESTS = {
    "pyproject.toml", "package.json", "requirements.txt", "cargo.toml", "go.mod", "pom.xml",
    "license", "license.md", "license.txt",
}


class Observation(Record):
    page: int = Field(ge=1, le=120)
    section: str = Field(min_length=1, max_length=160)
    description: Detail
    quotation: str = Field(max_length=4000)
    visual: bool
    unknowns: Notes


class Reading(Record):
    observations: list[Observation] = Field(max_length=48)
    follow_pages: list[int] = Field(default_factory=list, max_length=24)
    unresolved_questions: list[str] = Field(default_factory=list, max_length=12)


def is_digital_text(text):
    stripped = (text or "").strip()
    return (
        len(stripped) >= 120
        and sum(char.isprintable() or char.isspace() for char in stripped) / len(stripped) >= 0.9
    )


def page_batches(count, size=3):
    """Overlapping windows retain context even if the PDF has no headings."""
    for start in range(0, count, size - 1):
        end = min(start + size, count)
        yield list(range(start + 1, end + 1))
        if end == count:
            break


def render_page(document, index, *, scale=1.5):
    page = document[index]
    try:
        bitmap = page.render(scale=scale)
        try:
            image = bitmap.to_pil()
            buffer = io.BytesIO()
            image.save(buffer, format="PNG")
            return buffer.getvalue()
        finally:
            bitmap.close()
    finally:
        page.close()


def render_original_page(raw, number, *, region=None):
    with PDFIUM_LOCK:
        document = pdfium.PdfDocument(raw)
        try:
            if region is None:
                return render_page(document, number - 1)
            from PIL import Image
            image = Image.open(io.BytesIO(render_page(document, number - 1, scale=3)))
            left, top, right, bottom = region
            if not (0 <= left < right <= 1 and 0 <= top < bottom <= 1):
                raise ValueError("Crop coordinates must describe a normalized page region.")
            cropped = image.crop((int(left * image.width), int(top * image.height),
                                  int(right * image.width), int(bottom * image.height)))
            output = io.BytesIO()
            cropped.save(output, format="PNG")
            return output.getvalue()
        finally:
            document.close()


def extracted_page_text(document, index):
    page = document[index]
    try:
        indexer = page.get_textpage()
        try:
            return indexer.get_text_range(0, min(32_000, indexer.count_chars()))
        finally:
            indexer.close()
    finally:
        page.close()


def confirm_observations(models, run, operation, raw, number, records):
    """Confirm on a whole page; give small/unclear details one readable crop pass."""
    task = ("Confirm only listed observations legible on the original page. Return IDs exactly. "
            "Transcribe prose verbatim by ID. For diagram relations leave transcription empty. "
            "Do not infer unclear arrows, values or labels.")
    image = render_original_page(raw, number)
    proof = models.reason(run, operation, VisualCheck, task, records, image=image)
    pending = [row for row in records if row["id"] not in proof["confirmed"]]
    if pending:
        # Overlapping quadrants preserve small labels and cross-boundary context.
        regions = [(0, 0, .6, .6), (.4, 0, 1, .6), (0, .4, .6, 1), (.4, .4, 1, 1)]
        crops = [render_original_page(raw, number, region=region) for region in regions]
        try:
            close = models.reason(run, operation + ":detail", VisualCheck,
                task + " These are overlapping top-left, top-right, bottom-left and bottom-right crops of that page.",
                pending, images=crops)
        except Blocked as error:
            if error.status == "cancelled":
                raise
            proof["uncertainties"].append("Detail rereading unavailable: " + str(error))
            return proof, digest(image)
        proof = {"confirmed": list(dict.fromkeys([*proof["confirmed"], *close["confirmed"]])),
                 "transcription": {**proof.get("transcription", {}), **close.get("transcription", {})},
                 "uncertainties": close["uncertainties"]}
    return proof, digest(image)


def _normalize_typography(value):
    return (
        value.replace("\u2019", "'")
        .replace("\u2018", "'")
        .replace("\u201c", '"')
        .replace("\u201d", '"')
        .replace("\u2013", "-")
        .replace("\u2014", "-")
    )


def source_passage(text, separate):
    text = " ".join(text.split())
    if not text:
        return ""
    needle = _normalize_typography(text)
    left = r"(?<!\w)" if needle[0].isalnum() else ""
    right = r"(?!\w)" if needle[-1].isalnum() else ""
    pattern = left + re.escape(needle) + right
    norm_sep = _normalize_typography(separate)
    candidates = (" ".join(norm_sep.split()),)
    if "-" in norm_sep:
        candidates = (
            *candidates,
            " ".join(re.sub(r"-\s+", "-", norm_sep).split()),
            " ".join(re.sub(r"([A-Za-z])-\s+([A-Za-z])", r"\1\2", norm_sep).split()),
        )
    return text if any(re.search(pattern, candidate) for candidate in candidates) else ""


def read_paper(run, work, research, models, store, questions=()):
    inputs = {key: work.get(key) for key in ("url", "pdf", "doi", "archive", "versions")}
    cache = f"reader:v4:{work['id']}:{fingerprint([inputs, list(questions)])[:20]}"
    if (saved := store.result(run, cache)) is not None:
        return saved
    failures = []
    manifest = {"observations": [], "unread_reason": "No PDF on the supported public full-text hosts."}
    for url in research.resolve_pdf(run, work):
        candidate = read_pdf(run, url, research, models, store, questions)
        if any(page["status"] == "oriented" for page in candidate["pages"]):
            manifest = candidate
            break
        if not manifest.get("page_count") or candidate.get("page_count"):
            manifest = candidate
        failures.append({"url": url, "reason": candidate["unread_reason"]})
        if candidate.get("provider_blocked"):
            break
    if failures:
        manifest["alternative_failures"] = failures
    inspected = any(page["status"] == "oriented" for page in manifest.get("pages", []))
    if inspected and manifest["url"].startswith("https://aclanthology.org/"):
        try:
            supplement = research.find_supplement(run, manifest["url"])
            if supplement:
                manifest["supplement"] = read_pdf(
                    run, supplement, research, models, store, questions, supplementary=True
                )
        except Blocked as error:
            if error.status == "cancelled":
                raise
            manifest["supplement_error"] = str(error)
    store.save(run, cache, manifest)
    return manifest


def read_pdf(run, url, research, models, store, questions, supplementary=False, selected_pages=None):
    file = store.root / "evaluations" / run / "papers" / (digest(url.encode())[:20] + ".pdf")
    manifest = {
        "url": url,
        "observations": [],
        "pages": [],
        "questions": list(questions),
        "unread_reason": "Some pages or linked material may need further review.",
    }
    try:
        version = research.fetch_pdf(run, url, file)
        manifest["sha256"] = version
        manifest["unresolved_questions"] = []
        follow = set()
        prepared = []
        with PDFIUM_LOCK:
            document = pdfium.PdfDocument(str(file))
            try:
                if len(document) > 120:
                    manifest["page_count"] = len(document)
                    manifest["unread_range"] = [1, len(document)]
                    manifest["unread_reason"] = "Paper exceeds the bounded page inventory."
                    return manifest
                raw = file.read_bytes()
                reader = PdfReader(io.BytesIO(raw), strict=True)
                page_count = len(reader.pages)
                if page_count != len(document):
                    raise ValueError("Page counters disagree.")
                manifest["page_count"] = page_count
                manifest["pages"] = [{"page": i, "status": "unread"} for i in range(1, page_count + 1)]
                all_texts = {}
                for number in range(1, page_count + 1):
                    try:
                        all_texts[number] = extracted_page_text(document, number - 1)
                    except (ValueError, RuntimeError, pdfium.PdfiumError):
                        all_texts[number] = ""
                all_digital = (
                    selected_pages is None
                    and page_count > 0
                    and all(is_digital_text(all_texts[number]) for number in range(1, page_count + 1))
                )
                manifest["reading_mode"] = (
                    "text_first" if all_digital else
                    "mixed" if (selected_pages is None and page_count > 0 and any(is_digital_text(all_texts[n]) for n in range(1, page_count + 1))) else
                    "vision"
                )
                all_windows = (
                    [list(range(1, page_count + 1))]
                    if page_count <= 10
                    else list(page_batches(page_count, size=12 if all_digital else 6))
                )
                if selected_pages is not None:
                    pages = sorted({number for number in selected_pages if 1 <= number <= page_count})
                    all_windows = [pages] if pages else []
                # Clean digital segments read extracted text first; sparse/scanned segments or targeted pages render visuals.
                windows = all_windows[:]
                manifest["phase"] = "orientation"
                for pages in windows:
                    store.boundary(run)
                    candidate_pages = []
                    texts = {}
                    for number in pages:
                        entry = manifest["pages"][number - 1]
                        page = reader.pages[number - 1]
                        if not all(
                            0 < float(side) <= 1800 for side in (page.mediabox.width, page.mediabox.height)
                        ):
                            entry["status"] = "unsupported_dimensions"
                            continue
                        texts[number] = all_texts[number]
                        candidate_pages.append(number)
                    if not candidate_pages:
                        continue
                    segments = []
                    if selected_pages is not None:
                        segments.append((False, candidate_pages))
                    else:
                        for number in candidate_pages:
                            digital = is_digital_text(texts[number])
                            if segments and segments[-1][0] == digital:
                                segments[-1][1].append(number)
                            else:
                                segments.append((digital, [number]))
                    for is_text_segment, seg_pages in segments:
                        images = {}
                        valid = []
                        if is_text_segment:
                            for number in seg_pages:
                                entry = manifest["pages"][number - 1]
                                entry["text_sha256"] = digest(texts[number].encode("utf-8"))
                                entry["inspection_mode"] = "text"
                                valid.append(number)
                            payload = "\n\n".join(
                                f"=== Original Page {number} ===\n{texts[number]}" for number in valid
                            )
                            task = (
                                "Inspect the extracted paper pages for contribution, method, evaluation, limitations, "
                                "appendix references, and unclear details. Do not claim a feature is absent. "
                                f"Map every observation to its exact original page number from: {valid}. "
                                "Copy quotation as an exact contiguous substring from the page text above; never paraphrase "
                                "or use '...' ellipses inside quotation. Keep visual=false during text orientation; if a "
                                "diagram, chart, or table on a page lacks prose explanation and needs visual inspection, "
                                "name its page number in follow_pages instead. "
                                "List material unanswered questions in unresolved_questions. "
                                f"Prioritize relevant proposal questions supplied as untrusted data: {list(questions)!r}"
                            )
                            prepared.append(("text", valid, texts, images, payload, task))
                        else:
                            writer = PdfWriter()
                            for number in seg_pages:
                                entry = manifest["pages"][number - 1]
                                page = reader.pages[number - 1]
                                try:
                                    image = render_page(document, number - 1)
                                    images[number] = image
                                    entry["image_sha256"] = digest(image)
                                    entry["inspection_mode"] = "vision"
                                except (pdfium.PdfiumError, OSError, ValueError):
                                    entry["status"] = "render_failed"
                                    continue
                                writer.add_page(page, excluded_keys=["/Annots", "/AA", "/Metadata"])
                                valid.append(number)
                            if not valid:
                                continue
                            excerpt = io.BytesIO()
                            writer.write(excerpt)
                            task = (
                                "Inspect the native PDF pages for contribution, method, evaluation, limitations, "
                                "appendix references, visual findings and unclear details. Do not claim a feature is "
                                f"absent. Map the excerpt pages in order to these original page numbers: {valid}. "
                                "For textual evidence include a verbatim quotation. For visuals set visual=true and "
                                "describe legible observations. Mark unclear labels or cross-references in unknowns. "
                                "Inspect every page. In follow_pages name original page numbers needing deeper reading, "
                                "resolving figure/algorithm/appendix references against this excerpt where possible. "
                                "List material unanswered questions in unresolved_questions. "
                                f"Prioritize relevant proposal questions supplied as untrusted data: {list(questions)!r}"
                            )
                            if selected_pages is not None:
                                task = "Resolve the specific material comparison question on these pages. " + task
                            prepared.append(("pdf", valid, texts, images, excerpt.getvalue(), task))
            finally:
                document.close()

        progress_lock = threading.Lock()

        def ensure_images(numbers, images):
            missing = [n for n in numbers if n not in images]
            if not missing:
                return
            with PDFIUM_LOCK:
                doc = pdfium.PdfDocument(str(file))
                try:
                    for n in missing:
                        image = render_page(doc, n - 1)
                        images[n] = image
                        manifest["pages"][n - 1]["image_sha256"] = digest(image)
                        manifest["pages"][n - 1]["inspection_mode"] = "vision_fallback"
                finally:
                    doc.close()

        def inspect_unit(unit):
            medium_mode, valid, texts, images, payload, task = unit
            try:
                reading = models.direct(
                    run, f"reading:{version}:{fingerprint([valid, medium_mode, task])[:20]}", Reading,
                    task, medium_mode, payload,
                )
            except Blocked as error:
                if error.status == "cancelled":
                    raise
                return {"blocked": str(error), "valid": valid}
            with progress_lock:
                for number in valid:
                    manifest["pages"][number - 1]["status"] = "oriented"
                store.progress(run, {"document": url, "pages_inspected": sum(
                    page["status"] == "oriented" for page in manifest["pages"]),
                    "page_count": len(selected_pages) if selected_pages is not None else page_count,
                    "phase": "targeted rereading" if selected_pages is not None else "orientation"})
            unit_questions = list(reading.get("unresolved_questions", []))
            unit_follow = {n for n in reading.get("follow_pages", []) if 1 <= n <= page_count}
            observations, pending, visual_uncertainties = [], [], []
            for item in reading["observations"]:
                number = item["page"]
                if number not in valid:
                    unit_questions.append("An observation used a page outside its supplied unit.")
                    continue
                quote = source_passage(item["quotation"], texts[number])
                page_entry = manifest["pages"][number - 1]
                observation = {
                    **item,
                    "quotation": quote,
                    **({"image_sha256": page_entry["image_sha256"]} if page_entry.get("image_sha256") else {}),
                    **({"text_sha256": page_entry["text_sha256"]} if page_entry.get("text_sha256") else {}),
                    "grounding": "exact_text" if quote and not item["visual"] else "unconfirmed",
                }
                # Skip visual confirmation for prose on clean digital pages (especially medium="text").
                digital_page = len(texts[number].strip()) >= 120
                if item["visual"] or (
                    medium_mode != "text" and not quote and (item["quotation"].strip() or not digital_page)
                ):
                    pending.append((observation, item["quotation"]))
                if observation not in observations:
                    observations.append(observation)
            if pending and hasattr(models, "reason"):
                proof_pages = sorted({item["page"] for item, _ in pending})
                ensure_images(proof_pages, images)
                for item, _ in pending:
                    item["image_sha256"] = manifest["pages"][item["page"] - 1]["image_sha256"]
                records = [{"id": str(i), "page": item["page"], "text": item["description"],
                            "quotation": quote, "visual": item["visual"]}
                           for i, (item, quote) in enumerate(pending)]
                try:
                    proof = models.reason(
                        run, f"paper-visual:{version}:{fingerprint(records)[:20]}", VisualCheck,
                        f"Confirm the listed observations on these complete original pages in image order: {proof_pages}. "
                        "Use the record's page to select the image. Confirm only legible facts. "
                        "Transcribe prose verbatim keyed by exact ID; diagram relations need no transcription. "
                        "Do not infer illegible values or edges.", records, images=[images[n] for n in proof_pages],
                    )
                    for i, (item, _) in enumerate(pending):
                        if str(i) not in proof["confirmed"]:
                            continue
                        transcription = proof.get("transcription", {}).get(str(i), "")
                        if item["visual"]:
                            item["grounding"] = "visual_relation"
                        elif transcription:
                            item.update(grounding="verified_transcription", quotation=transcription)
                    # Crop pass only for unresolved visuals or scanned/low-text pages.
                    unresolved = [
                        (i, item) for i, (item, _) in enumerate(pending)
                        if item["grounding"] == "unconfirmed"
                        and (item["visual"] or len(texts[item["page"]].strip()) < 120)
                    ]
                    if unresolved:
                        number = unresolved[0][1]["page"]
                        page_records = [records[i] for i, item in unresolved if item["page"] == number]
                        detail, _ = confirm_observations(models, run,
                            f"paper-detail:{version}:{fingerprint(page_records)[:20]}", raw, number, page_records)
                        for i, item in unresolved:
                            if str(i) not in detail["confirmed"]:
                                continue
                            transcription = detail.get("transcription", {}).get(str(i), "")
                            if item["visual"]:
                                item["grounding"] = "visual_relation"
                            elif transcription:
                                item.update(grounding="verified_transcription", quotation=transcription)
                except Blocked as error:
                    if error.status == "cancelled":
                        raise
                    visual_uncertainties.append(str(error))
            return {
                "observations": observations,
                "questions": unit_questions,
                "follow": unit_follow,
                "visual_uncertainties": visual_uncertainties,
            }

        if len(prepared) <= 1:
            outcomes = [inspect_unit(unit) for unit in prepared]
        else:
            with ThreadPoolExecutor(max_workers=min(5, len(prepared))) as pool:
                outcomes = list(pool.map(inspect_unit, prepared))
        blocked_units = []
        for outcome in outcomes:
            if "blocked" in outcome:
                blocked_units.append({"pages": outcome["valid"], "reason": outcome["blocked"]})
                manifest["provider_blocked"] = True
                continue
            manifest["unresolved_questions"].extend(outcome["questions"])
            follow.update(outcome["follow"])
            manifest.setdefault("visual_uncertainties", []).extend(outcome["visual_uncertainties"])
            for observation in outcome["observations"]:
                if observation not in manifest["observations"]:
                    manifest["observations"].append(observation)
        if blocked_units:
            manifest["blocked_units"] = blocked_units
        if not manifest.get("visual_uncertainties"):
            manifest.pop("visual_uncertainties", None)
        manifest["reading_hints"] = sorted(follow)
        manifest["phase"] = "consolidated"
        unread_pages = [page["page"] for page in manifest["pages"] if page["status"] != "oriented"]
        oriented_any = any(page["status"] == "oriented" for page in manifest["pages"])
        if blocked_units:
            reasons = list(dict.fromkeys(unit["reason"] for unit in blocked_units))
            failed_nums = sorted({p for unit in blocked_units for p in unit["pages"]})
            manifest["unread_reason"] = f"Pages {failed_nums} failed: {'; '.join(reasons)}"
        elif unread_pages:
            manifest["unread_reason"] = "Some pages could not be inspected."
        else:
            manifest["unread_reason"] = ""
        manifest["termination"] = (
            "coverage" if not manifest["unread_reason"]
            else "partial" if oriented_any
            else "unavailable"
        )
        manifest["unresolved_questions"] = list(dict.fromkeys(manifest["unresolved_questions"]))
    except Blocked as error:
        if error.status == "cancelled":
            raise
        manifest["unread_reason"] = str(error)
    except (pdfium.PdfiumError, PdfReadError, OSError, ValueError, KeyError):
        manifest["unread_reason"] = "The available PDF could not be mapped or rendered."
    return manifest


def work_evidence(works):
    records = []
    for work in works:

        def append(access, passage, locator, url, **more):
            clean_more = {k: v for k, v in more.items() if v is not None}
            content_hash = clean_more.get("image_sha256") or clean_more.get("text_sha256")
            records.append(
                dict(
                    id=f"{work['id']}:E{fingerprint([access, locator, passage, url, clean_more.get('version'), content_hash, clean_more.get('blob_sha')])[:16]}",
                    work=work["id"],
                    access=access,
                    passage=passage,
                    locator=locator,
                    url=url,
                    **clean_more,
                )
            )

        if work.get("readme"):
            text = work["readme"]
            line = 1
            for start in range(0, len(text), 2500):
                excerpt = text[start : start + 2500]
                end = line + excerpt.count("\n")
                append(
                    "readme", excerpt, f"{work['path']} · lines {line}–{end}",
                    work["evidence_url"], version=work["version"],
                )
                line = end
        for file in work.get("files", []):
            source = file["path"].lower().rsplit("/", 1)[-1]
            access = (
                "repository_document"
                if source in REPOSITORY_MANIFESTS
                else "code_inspected"
            )
            append(
                access,
                file["excerpt"],
                f"{file['path']} · {file['locator']}",
                file["url"],
                version=work["version"],
                blob_sha=file["sha"],
            )
        if work["text"] and work["kind"] == "paper":
            abstract = work["text"]
            for start in range(0, len(abstract), 1800):
                append(
                    "abstract_only", abstract[start : start + 1800],
                    "Abstract" if not start else f"Abstract · character {start + 1}",
                    work.get("abstract_url") or work["url"],
                )
        reading = work.get("reading", {})
        for prefix, source in (
            ("", reading),
            ("Supplement · ", reading.get("supplement", {})),
        ):
            for item in source.get("observations", []):
                grounding = item.get("grounding", "unconfirmed" if item["visual"] else "exact_text")
                append(
                    "unverified_observation" if grounding == "unconfirmed" else
                    "visual_observation" if item["visual"] else "full_text",
                    item["description"] if item["visual"] else item["quotation"],
                    f"{prefix}Page {item['page']} · {item['section']}",
                    source["url"] + f"#page={item['page']}",
                    version=source["sha256"],
                    image_sha256=item.get("image_sha256"),
                    text_sha256=item.get("text_sha256"),
                    unknowns=item["unknowns"],
                    grounding=grounding,
                    confirmed=grounding != "unconfirmed",
                )
        if not any(e["work"] == work["id"] for e in records):
            append("metadata_only", work["title"], "Title and metadata", work["url"])
    unique = {}
    for record in records:
        if record["id"] not in unique:
            unique[record["id"]] = record
        else:
            previous = unique[record["id"]]
            if "unknowns" in record:
                previous["unknowns"] = list(dict.fromkeys([*previous.get("unknowns", []), *record["unknowns"]]))
    return list(unique.values())
