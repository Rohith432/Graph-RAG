"""Build the corpus files from the committed text sources: python -m evaluation.build_corpus OUT_DIR [--suite PATH]

The output is byte-identical between runs with the same library versions. The binary formats are not committed.
"""

from __future__ import annotations

import argparse
import io
import re
import shutil
import zipfile
from datetime import datetime
from pathlib import Path
from xml.sax.saxutils import escape  # noqa: S406 - escapes our own text, parses nothing

import numpy as np
from docx import Document
from openpyxl import Workbook
from PIL import Image, ImageDraw, ImageFilter, ImageFont
from pptx import Presentation
from pptx.util import Pt
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer

from .corpus_text import ROOT, documents, sources, use_suite

EPOCH = datetime(2024, 1, 1)  # fixed timestamps keep the output reproducible


def _lines(source: Path) -> list[str]:
    return [line for line in source.read_text(encoding="utf-8").splitlines() if line.strip()]


def _cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _tables_and_text(lines: list[str]):
    """Yield ("table", rows) or ("line", text)."""
    rows: list[list[str]] = []
    for line in [*lines, ""]:
        if line.startswith("|"):
            if not re.fullmatch(r"[|\s-]+", line):
                rows.append(_cells(line))
            continue
        if rows:
            yield "table", rows
            rows = []
        if line:
            yield "line", line


def _stable_zip(data: bytes, out: Path) -> None:
    """Rewrite an Office file with fixed entry dates and order."""
    stamp = rb"\g<1>" + EPOCH.strftime("%Y-%m-%dT%H:%M:%SZ").encode() + rb"\g<2>"
    with zipfile.ZipFile(io.BytesIO(data)) as old, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as new:
        for name in sorted(old.namelist()):
            content = old.read(name)
            if name == "docProps/core.xml":
                content = re.sub(rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*(<)", stamp, content)
            new.writestr(zipfile.ZipInfo(name, EPOCH.timetuple()[:6]), content, zipfile.ZIP_DEFLATED)


def build_docx(source: Path, out: Path) -> None:
    doc = Document()
    for kind, item in _tables_and_text(_lines(source)):
        if kind == "table":
            table = doc.add_table(rows=0, cols=len(item[0]))
            for row in item:
                for cell, text in zip(table.add_row().cells, row, strict=True):
                    cell.text = text
        elif item.startswith("#"):
            marks, text = item.split(" ", 1)
            doc.add_heading(text, level=len(marks))
        else:
            doc.add_paragraph(item)
    buffer = io.BytesIO()
    doc.save(buffer)
    _stable_zip(buffer.getvalue(), out)


def build_xlsx(source: Path, out: Path) -> None:
    book = Workbook()
    book.remove(book.active)
    sheet = None
    for kind, item in _tables_and_text(_lines(source)):
        if kind == "line":
            sheet = book.create_sheet(item.lstrip("# "))
        else:
            for row in item:
                sheet.append([int(cell) if cell.isdigit() else cell for cell in row])
    buffer = io.BytesIO()
    book.save(buffer)
    _stable_zip(buffer.getvalue(), out)


def build_pptx(source: Path, out: Path) -> None:
    deck = Presentation()
    for block in re.split(r"^# ", source.read_text(encoding="utf-8"), flags=re.M)[1:]:
        title, *lines = [line for line in block.splitlines() if line.strip()]
        slide = deck.slides.add_slide(deck.slide_layouts[1])
        slide.shapes.title.text = title
        body = slide.placeholders[1].text_frame
        bullets = [line.removeprefix("- ") for line in lines if not line.startswith("NOTES: ")]
        body.text = bullets[0]
        for text in bullets[1:]:
            body.add_paragraph().text = text
        for paragraph in body.paragraphs:
            paragraph.font.size = Pt(18)
        slide.notes_slide.notes_text_frame.text = "\n".join(
            line.removeprefix("NOTES: ") for line in lines if line.startswith("NOTES: ")
        )
    buffer = io.BytesIO()
    deck.save(buffer)
    _stable_zip(buffer.getvalue(), out)


def build_pdf(source: Path, out: Path, author: str = "Coastal Safety Board") -> None:
    styles = getSampleStyleSheet()
    story = []
    for line in _lines(source):
        level = len(line) - len(line.lstrip("#"))
        style = styles["BodyText"] if not level else styles["Title" if level == 1 else "Heading2"]
        story += [Paragraph(escape(line.lstrip("# ")), style), Spacer(1, 5)]
    title = _lines(source)[0].lstrip("# ")
    SimpleDocTemplate(str(out), pagesize=A4, title=title, author=author, invariant=1).build(story)


def build_scan(source: Path, out: Path) -> None:
    """A page image with slight rotation, blur and noise, and no text layer."""
    width, height, margin = 1654, 2339, 190  # A4 at 200 dpi
    page = Image.new("L", (width, height), 246)
    draw, font, y = ImageDraw.Draw(page), ImageFont.load_default(31), 200
    for line in source.read_text(encoding="utf-8").splitlines():
        row = ""
        for word in line.lstrip("# ").split():
            if draw.textlength(f"{row} {word}", font) > width - 2 * margin:
                draw.text((margin, y), row, 30, font)
                row, y = "", y + 44
            row = f"{row} {word}".strip()
        draw.text((margin, y), row, 30, font)
        y += 44 if line.strip() else 22
    if y > height - 100:
        raise ValueError(f"{source.name} does not fit on one scanned page")
    page = page.rotate(0.5, resample=Image.Resampling.BICUBIC, fillcolor=246).filter(ImageFilter.GaussianBlur(0.7))
    noise = np.random.default_rng(12).normal(0, 7, (height, width))
    page = Image.fromarray(np.clip(np.asarray(page) + noise, 0, 255).astype(np.uint8))
    canvas = Canvas(str(out), pagesize=A4, invariant=1)
    canvas.drawImage(ImageReader(page), 0, 0, *A4)
    canvas.save()


BUILDERS = {"docx": build_docx, "xlsx": build_xlsx, "pptx": build_pptx, "pdf": build_pdf, "scan": build_scan}


def build(out: Path) -> dict[str, Path]:
    """Write every document into `out`; return document id -> path."""
    out.mkdir(parents=True, exist_ok=True)
    paths = {}
    for doc_id, doc in documents().items():
        paths[doc_id] = out / doc["file"]
        source = sources() / doc["source"]
        if doc["format"] in BUILDERS:
            BUILDERS[doc["format"]](source, paths[doc_id], **({"author": doc["author"]} if "author" in doc else {}))
        else:
            shutil.copyfile(source, paths[doc_id])
    return paths


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    parser.add_argument("--suite", type=Path, default=ROOT)
    args = parser.parse_args()
    use_suite(args.suite)
    print(f"{len(build(args.out))} documents written")
