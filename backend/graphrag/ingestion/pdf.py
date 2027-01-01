"""PDF (pypdfium2 text, pdfplumber tables, OCR for pages without text) and image OCR."""

from __future__ import annotations

import io
import math
import re
import tempfile
import threading
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image, ImageOps

from ..interfaces import IngestError
from . import sandbox
from .safety import MAX_PIXELS, check_pixels, open_image
from .text import Out, clean, date_line

OCR_TIMEOUT_S = 90
MIN_PAGE_CHARS = 20  # fewer visible characters than this and the page is treated as a scan
_PDFIUM = threading.Lock()  # PDFium is not thread-safe


def ocr(image: Image.Image) -> str:
    with tempfile.TemporaryDirectory(prefix="graphrag-ocr-") as work:
        image.save(Path(work, "page.png"))
        sandbox.run(["tesseract", f"{work}/page.png", f"{work}/text", "-l", "eng"], work, OCR_TIMEOUT_S)
        result = Path(work, "text.txt")
        if result.is_symlink() or not result.is_file():
            raise IngestError("Text recognition failed.")
        return result.read_text(errors="replace")


def _unwrap(text: str) -> list[str]:
    """Join visually wrapped lines into paragraphs: a short line ending a sentence closes one."""
    lines = [line.strip() for line in text.split("\n")]
    width = max(map(len, lines), default=0)
    paragraphs, current = [], []
    for line in lines:
        if line:
            current.append(line)
        if current and (not line or (len(line) < 0.8 * width and line[-1] in ".!?:")):
            paragraphs.append(" ".join(current))
            current = []
    if current:
        paragraphs.append(" ".join(current))
    return paragraphs


def _pdf_date(value: str) -> str | None:
    m = re.match(r"D:(\d{4})(\d\d)(\d\d)", value or "")
    return "-".join(m.groups()) if m else None


def parse_pdf(data: bytes, out: Out, max_pages: int, max_ocr_pages: int) -> None:
    with _PDFIUM:
        try:
            document = pdfium.PdfDocument(data)
        except pdfium.PdfiumError as error:
            if "password" in str(error).lower():
                raise IngestError("Password-protected PDFs are not supported.") from None
            raise IngestError("The PDF is corrupt and could not be opened.") from None
        try:
            _read_pdf(document, data, out, max_pages, max_ocr_pages)
        finally:
            document.close()


def _read_pdf(document, data: bytes, out: Out, max_pages: int, max_ocr_pages: int) -> None:
    if len(document) > max_pages:
        raise IngestError("The PDF has more pages than the limit allows.")
    out.set_meta("pages", len(document))
    info = document.get_metadata_dict()
    out.set_meta("title", info.get("Title"))
    out.set_meta("author", info.get("Author"))
    out.set_meta("created", _pdf_date(info.get("CreationDate", "")))
    out.set_meta("modified", _pdf_date(info.get("ModDate", "")))
    plumber = None
    ocr_used = skipped = 0
    try:
        for index in range(len(document)):
            number = index + 1
            page = document[index]
            textpage = page.get_textpage()
            text = clean(textpage.get_text_bounded())
            textpage.close()
            if number == 1:
                out.set_meta("doc_date", date_line(text))
            objects = [o.type for o in page.get_objects(max_depth=2)]
            if len("".join(text.split())) < MIN_PAGE_CHARS and objects:
                if ocr_used >= max_ocr_pages:
                    skipped += 1
                else:
                    ocr_used += 1
                    width, height = page.get_size()
                    scale = min(200 / 72, math.sqrt(MAX_PIXELS / max(width * height, 1)) * 0.99)
                    image = page.render(scale=scale, grayscale=True).to_pil()
                    scanned = ocr(image)
                    if number == 1 and "doc_date" not in out.meta:
                        out.set_meta("doc_date", date_line(scanned))
                    out.paragraphs(scanned, "ocr", number)
                    page.close()
                    continue
            tables = []
            # ruled tables need line art; skip the slow layout analysis otherwise
            if 4 <= objects.count(pdfium_c.FPDF_PAGEOBJ_PATH) <= 5000:
                plumber = plumber or pdfplumber.open(io.BytesIO(data))
                tables = [t for t in (found.extract() for found in plumber.pages[index].find_tables()) if _is_table(t)]
                plumber.pages[index].close()
            # table rows are emitted once, as table blocks
            in_tables = {"".join(clean("".join(c or "" for c in row)).split()) for table in tables for row in table}
            body = "\n".join(line for line in text.split("\n") if "".join(line.split()) not in in_tables - {""})
            for paragraph in _unwrap(body):
                out.add(paragraph, "text", number)
            for table in tables:
                out.table(table, number)
            page.close()
    finally:
        if plumber is not None:
            plumber.close()
    if skipped:
        out.warnings.append(f"{skipped} scanned page(s) were not read: the OCR page limit was reached.")


def _is_table(rows: list[list[str | None]]) -> bool:
    return len(rows) >= 2 and max(len(r) for r in rows) >= 2


def parse_image(data: bytes, media: str, out: Out, max_pages: int, max_ocr_pages: int) -> None:
    with open_image(data, media) as image:
        frames = getattr(image, "n_frames", 1) if media == "image/tiff" else 1
        if frames > max_pages:
            raise IngestError("The image has more pages than the limit allows.")
        out.set_meta("pages", frames)
        for index in range(min(frames, max_ocr_pages)):
            image.seek(index)
            check_pixels(image)
            frame = ImageOps.exif_transpose(image).convert("RGBA")
            flat = Image.alpha_composite(Image.new("RGBA", frame.size, "white"), frame).convert("L")
            out.paragraphs(ocr(flat), "ocr", index + 1)
        if frames > max_ocr_pages:
            out.warnings.append(f"{frames - max_ocr_pages} page(s) were not read: the OCR page limit was reached.")
    out.set_meta("doc_date", date_line("\n".join(b.text for b in out.blocks[:20])))
