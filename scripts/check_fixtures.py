"""Check frozen fixture IDs, source isolation, PDF bounds and rendered figures."""

import argparse
import json
from pathlib import Path

import pypdfium2 as pdfium
from PIL import Image, ImageOps
from pypdf import PdfReader

from synovate.intake import pdf_manifest, validate
from synovate.storage import digest

ROOT = Path(__file__).resolve().parents[1]
ALLOWED = tuple(f"synopsis-{i:02}.pdf" for i in range(1, 4))


def check(directory=None):
    benchmarks = ROOT / "benchmarks"
    manifest = json.loads((benchmarks / "evaluator" / "manifest.json").read_text(encoding="utf-8"))
    for name, checksum in manifest["source_hashes"].items():
        assert digest((ROOT / name).read_bytes()) == checksum
    sheets = []
    for case, name in zip(manifest["cases"], ALLOWED, strict=True):
        assert name == case["input"]
        pdf = benchmarks / "inputs" / name
        raw = pdf.read_bytes()
        assert digest(raw) == case["sha256"]
        assert len(pdf_manifest(raw)) == case["pages"]
        text_path = pdf.with_suffix(".md")
        source = text_path.read_bytes()
        assert digest(source) == case["text_sha256"]
        assert validate(text_path.name, source)[1] == "md"
        assert b"PRIVATE EVALUATOR" not in source
        assert b"3799830.3799839" not in source
        assert b"RishabhPande" not in source
        words = " ".join(page.extract_text() for page in PdfReader(pdf).pages)
        assert "PRIVATE EVALUATOR" not in words and "Architecture" not in words[:12]
        document = pdfium.PdfDocument(raw)
        snapshots = []
        try:
            for page in document:
                try:
                    bitmap = page.render(scale=1.1)
                    try:
                        image = bitmap.to_pil().convert("RGB")
                    finally:
                        bitmap.close()
                    bounds = ImageOps.invert(image.convert("L")).getbbox()
                    assert bounds and min(bounds[:2]) > 14
                    assert bounds[2] < image.width - 14 and bounds[3] < image.height - 14
                    snapshots.append(image)
                finally:
                    page.close()
        finally:
            document.close()
        sheets.append(snapshots)
        print(f"{name}: {len(snapshots)} pages, validated margins and frozen hashes")
    if directory:
        directory.mkdir(exist_ok=True, parents=True)
        for i, pages in enumerate(sheets, 1):
            width = max(page.width for page in pages) + 12
            height = max(page.height for page in pages)
            sheet = Image.new("RGB", (width * len(pages), height), "#e5e8e4")
            for column, page in enumerate(pages):
                sheet.paste(page, (column * width, 0))
            sheet.save(directory / f"fixture-{i}.png")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--contact-sheets", type=Path)
    check(parser.parse_args().contact_sheets)
