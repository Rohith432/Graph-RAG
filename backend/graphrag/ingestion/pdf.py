"""PDF (pypdfium2 text, pdfplumber tables, OCR for pages without text) and image OCR.

Untrusted bytes are parsed only in a child process (`child`) with a memory limit, started through sandbox.py. It gets the
file and a JSON request in a work directory, and leaves JSON and PNG files there. Its output is treated as untrusted too.
"""

from __future__ import annotations

import io
import json
import math
import os
import re
import sys
import sysconfig
import tempfile
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium
import pypdfium2.raw as pdfium_c
from PIL import Image, ImageOps
from pydantic import BaseModel

from ..interfaces import IngestError
from ..models import Block
from . import sandbox
from .text import Out, clean, date_line

OCR_TIMEOUT_S = 90
PARSE_TIMEOUT_S = 600
PARSE_MEMORY_MB = 1536
MAX_PIXELS = 40_000_000  # per page or image
MAX_SCAN_BYTES = 1 << 30  # all page images of one document, on disk
MIN_PAGE_CHARS = 20  # fewer visible characters than this and the page is treated as a scan
_CORRUPT = "The file could not be parsed; it may be corrupt or unsupported."
_OVER_LIMIT = "The file is corrupt or needs more memory or time than the limit allows."
_IMAGE_FORMATS = {"image/png": "PNG", "image/jpeg": "JPEG", "image/tiff": "TIFF", "image/webp": "WEBP"}
# The base interpreter without site, so that the child needs no access to the virtual environment's own directory.
_CHILD = [os.path.realpath(sys.executable), "-I", "-S", "-c",
          "import sys; sys.path[:0] = sys.argv[1:]; from graphrag.ingestion.pdf import child; child()"]  # fmt: skip
_IMPORTS = tuple(dict.fromkeys(
    [str(Path(__file__).resolve().parents[2]), *(os.path.realpath(sysconfig.get_path(k)) for k in ("purelib", "platlib"))]
))  # fmt: skip


class Extracted(BaseModel):
    """What the child returns. `scans` are the pages left as PAGE.png for OCR, in order."""

    error: str | None = None
    meta: dict[str, str | int] = {}
    warnings: list[str] = []
    blocks: list[Block] = []
    scans: list[int] = []


# ---------- server side ----------
def parse_pdf(data: bytes, out: Out, max_pages: int, max_ocr_pages: int) -> None:
    _parse(data, "application/pdf", out, max_pages, max_ocr_pages)


def parse_image(data: bytes, media: str, out: Out, max_pages: int, max_ocr_pages: int) -> None:
    _parse(data, media, out, max_pages, max_ocr_pages)
    out.set_meta("doc_date", date_line("\n".join(b.text for b in out.blocks[:20])))


def _parse(data: bytes, media: str, out: Out, max_pages: int, max_ocr_pages: int) -> None:
    with tempfile.TemporaryDirectory(prefix="graphrag-parse-") as work:
        Path(work, "input").write_bytes(data)
        request = {"media": media, "max_pages": max_pages, "max_ocr_pages": max_ocr_pages, "max_chars": out.chars_left}
        Path(work, "request.json").write_text(json.dumps(request))
        sandbox.run(
            [*_CHILD, *_IMPORTS], work, min(PARSE_TIMEOUT_S, out.seconds_left()), memory_mb=PARSE_MEMORY_MB,
            cpu_s=PARSE_TIMEOUT_S, readable=(sys.base_prefix, *_IMPORTS), failure=_OVER_LIMIT,
        )  # fmt: skip
        found = Extracted.model_validate_json(_result(work, "result.json", 4 * out.chars_left + (16 << 20)))
        if found.error:
            raise IngestError(found.error)
        if len(found.scans) > max_ocr_pages:
            raise IngestError(_CORRUPT)
        out.meta.update(found.meta)
        out.warnings += found.warnings
        scans = iter(found.scans)
        scan = next(scans, None)
        for block in [*found.blocks, None]:
            while scan is not None and (block is None or scan < (block.page or 0)):
                text = _ocr(work, scan, out)
                if scan == 1 and media == "application/pdf" and "doc_date" not in out.meta:
                    out.set_meta("doc_date", date_line(text))
                out.paragraphs(text, "ocr", scan)
                scan = next(scans, None)
            if block is not None:
                out.add(block.text, block.kind, block.page)


def _result(work: str, name: str, limit: int) -> bytes:
    """Read a file left by a confined program. A link could point anywhere on this side, so it is refused."""
    path = Path(work, name)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise IngestError(_CORRUPT)
    return path.read_bytes()


def _ocr(parent: str, page: int, out: Out) -> str:
    image = Path(parent, f"{page}.png")
    if image.is_symlink() or not image.is_file():
        raise IngestError(_CORRUPT)
    # a new directory, so that nothing the parsing child left behind is in tesseract's way
    with tempfile.TemporaryDirectory(prefix="graphrag-ocr-") as work:
        image.rename(Path(work, "page.png"))
        argv = ["tesseract", f"{work}/page.png", f"{work}/text", "-l", "eng"]
        sandbox.run(argv, work, min(OCR_TIMEOUT_S, out.seconds_left()))
        # replaced characters and newlines as a text-mode read gives them
        return io.TextIOWrapper(io.BytesIO(_result(work, "text.txt", 32 << 20)), "utf-8", "replace").read()


# ---------- child side ----------
class Scans:
    """Page images handed over for OCR."""

    def __init__(self) -> None:
        self.pages: list[int] = []
        self._bytes = 0

    def add(self, page: int, image: Image.Image) -> None:
        name = f"{page}.png"
        image.save(name)
        self._bytes += os.path.getsize(name)
        if self._bytes > MAX_SCAN_BYTES:
            raise IngestError("The scanned pages are too large to be processed.")
        self.pages.append(page)


def child() -> None:
    """Entry point of the child process; the work directory is the current one."""
    try:
        request = json.loads(Path("request.json").read_text())
        data, media = Path("input").read_bytes(), request["media"]
        out, scans = Out(request["max_chars"]), Scans()
        if media == "application/pdf":
            _extract_pdf(data, out, scans, request["max_pages"], request["max_ocr_pages"])
        else:
            _extract_image(data, media, out, scans, request["max_pages"], request["max_ocr_pages"])
        result = Extracted(meta=out.meta, warnings=out.warnings, blocks=out.blocks, scans=scans.pages)
    except IngestError as error:
        result = Extracted(error=str(error))
    except MemoryError:
        result = Extracted(error=_OVER_LIMIT)
    except Exception:  # library messages can contain paths or document text
        result = Extracted(error=_CORRUPT)
    Path("result.json").write_text(result.model_dump_json(), encoding="utf-8")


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


def _extract_pdf(data: bytes, out: Out, scans: Scans, max_pages: int, max_ocr_pages: int) -> None:
    try:
        document = pdfium.PdfDocument(data)
    except pdfium.PdfiumError as error:
        if "password" in str(error).lower():
            raise IngestError("Password-protected PDFs are not supported.") from None
        raise IngestError("The PDF is corrupt and could not be opened.") from None
    try:
        _read_pdf(document, data, out, scans, max_pages, max_ocr_pages)
    finally:
        document.close()


def _render(page) -> Image.Image:
    width, height = page.get_size()
    scale = min(200 / 72, math.sqrt(MAX_PIXELS / max(width * height, 1)) * 0.99)
    if math.ceil(width * scale) * math.ceil(height * scale) > MAX_PIXELS:  # an extremely long, thin page
        raise IngestError("A page of the PDF is too large to be read.")
    return page.render(scale=scale, grayscale=True).to_pil()


def _read_pdf(document, data: bytes, out: Out, scans: Scans, max_pages: int, max_ocr_pages: int) -> None:
    if len(document) > max_pages:
        raise IngestError("The PDF has more pages than the limit allows.")
    out.set_meta("pages", len(document))
    info = document.get_metadata_dict()
    out.set_meta("title", info.get("Title"))
    out.set_meta("author", info.get("Author"))
    out.set_meta("created", _pdf_date(info.get("CreationDate", "")))
    out.set_meta("modified", _pdf_date(info.get("ModDate", "")))
    plumber = None
    skipped = 0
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
                if len(scans.pages) >= max_ocr_pages:
                    skipped += 1
                else:
                    scans.add(number, _render(page))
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


def _extract_image(data: bytes, media: str, out: Out, scans: Scans, max_pages: int, max_ocr_pages: int) -> None:
    try:
        image = Image.open(io.BytesIO(data), formats=[_IMAGE_FORMATS[media]])
    except Image.DecompressionBombError:
        raise IngestError("The image has too many pixels.") from None
    with image:
        frames = getattr(image, "n_frames", 1) if media == "image/tiff" else 1
        if frames > max_pages:
            raise IngestError("The image has more pages than the limit allows.")
        out.set_meta("pages", frames)
        for index in range(min(frames, max_ocr_pages)):
            image.seek(index)
            if image.width * image.height > MAX_PIXELS:  # known from the header, before any pixel is decoded
                raise IngestError("The image has too many pixels.")
            frame = ImageOps.exif_transpose(image).convert("RGBA")
            scans.add(index + 1, Image.alpha_composite(Image.new("RGBA", frame.size, "white"), frame).convert("L"))
        if frames > max_ocr_pages:
            out.warnings.append(f"{frames - max_ocr_pages} page(s) were not read: the OCR page limit was reached.")
