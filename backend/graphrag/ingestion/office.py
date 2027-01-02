"""DOCX, PPTX, XLSX (run in the parsing child) and the sandboxed LibreOffice conversion of DOC (run by the server).
Zip safety is checked by the caller. Libraries are imported per format, to keep the child's start short."""

from __future__ import annotations

import io
import tempfile
import threading
from pathlib import Path

from ..interfaces import IngestError
from . import sandbox
from .safety import check_ooxml
from .text import Headings, Out, date_line

DOC_TIMEOUT_S = 120
_CONVERSION = threading.Lock()  # one LibreOffice at a time


def _properties(props, out: Out) -> None:
    out.set_meta("title", getattr(props, "title", None))
    out.set_meta("author", getattr(props, "author", None) or getattr(props, "creator", None))
    for key in ("created", "modified"):
        if value := getattr(props, key, None):
            out.set_meta(key, value.isoformat())


def _doc_date(out: Out) -> None:
    out.set_meta("doc_date", date_line("\n".join(b.text for b in out.blocks[:20])))


def parse_docx(data: bytes, out: Out) -> None:
    import docx
    from docx.table import Table

    document = docx.Document(io.BytesIO(data))
    _properties(document.core_properties, out)
    headings = Headings()
    for item in document.iter_inner_content():
        if isinstance(item, Table):
            rows = []
            for row in item.rows:
                cells = row.cells
                # a horizontally merged cell is returned once per column it spans
                rows.append(["" if i and c._tc is cells[i - 1]._tc else c.text for i, c in enumerate(cells)])
            out.table(rows, section=headings.path)
            continue
        style = (item.style.name if item.style is not None else "") or ""
        level = style.removeprefix("Heading ") if style.startswith("Heading ") else ("0" if style == "Title" else "")
        if level.isdigit() and item.text.strip():
            out.add(item.text, "heading", section=headings.push(int(level), item.text))
        else:
            kind = "list" if style.startswith("List") else "code" if "code" in style.lower() else "text"
            out.add(item.text, kind, section=headings.path)
    _doc_date(out)


def _shapes(shapes):
    for shape in shapes:
        if hasattr(shape, "shapes"):  # group
            yield from _shapes(shape.shapes)
        else:
            yield shape


def parse_pptx(data: bytes, out: Out, max_pages: int) -> None:
    import pptx

    deck = pptx.Presentation(io.BytesIO(data))
    _properties(deck.core_properties, out)
    if len(deck.slides) > max_pages:
        raise IngestError("The presentation has more slides than the limit allows.")
    out.set_meta("pages", len(deck.slides))
    for number, slide in enumerate(deck.slides, 1):
        title_shape = slide.shapes.title
        title = " ".join(title_shape.text.split()) if title_shape is not None else ""
        section = title or f"Slide {number}"
        if title:
            out.add(title, "heading", number, section)
        for shape in _shapes(slide.shapes):
            if title_shape is not None and shape.shape_id == title_shape.shape_id:
                continue
            if shape.has_text_frame:
                out.add("\n".join(p.text for p in shape.text_frame.paragraphs if p.text.strip()), "text", number, section)
            elif getattr(shape, "has_table", False):
                out.table(([c.text for c in row.cells] for row in shape.table.rows), number, section)
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None:
            if notes := slide.notes_slide.notes_text_frame.text.strip():
                out.add("Speaker notes: " + notes, "text", number, section)
    _doc_date(out)


def parse_xlsx(data: bytes, out: Out, max_pages: int, max_cells: int) -> None:
    import openpyxl

    book = openpyxl.load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
    try:
        _properties(book.properties, out)
        if len(book.worksheets) > max_pages:
            raise IngestError("The workbook has more sheets than the limit allows.")
        out.set_meta("pages", len(book.worksheets))
        cells = 0

        def rows(sheet):
            nonlocal cells
            for row in sheet.iter_rows(values_only=True):
                cells += len(row) or 1
                if cells > max_cells:  # a far-away cell makes the reader pad millions of empty ones
                    raise IngestError("The workbook has more cells than the limit allows.")
                yield [v.isoformat() if hasattr(v, "isoformat") else v for v in row]

        for number, sheet in enumerate(book.worksheets, 1):
            if sheet.sheet_state != "visible":
                out.warnings.append("A hidden sheet was skipped.")
                continue
            sheet.reset_dimensions()  # the declared range is untrusted
            out.table(rows(sheet), number, sheet.title)
    finally:
        book.close()


def convert_doc(data: bytes, out: Out) -> bytes:
    """Return the document as a checked DOCX."""
    with _CONVERSION, tempfile.TemporaryDirectory(prefix="graphrag-doc-") as work:
        source = Path(work, "input.doc")
        source.write_bytes(data)
        sandbox.run(
            ["soffice", f"-env:UserInstallation=file://{work}/profile", "--headless", "--norestore",
             "--infilter=MS Word 97", "--convert-to", "docx", "--outdir", f"{work}/out", str(source)],
            work, min(DOC_TIMEOUT_S, out.seconds_left()), require_sandbox=True,
        )  # fmt: skip
        result = Path(work, "out", "input.docx")
        # the converter handled hostile input: its output is untrusted too, and must not be a link out of the directory
        if result.is_symlink() or not result.is_file():
            raise IngestError("The file could not be converted; it may be corrupt or unsupported.")
        converted = result.read_bytes()
    check_ooxml(converted, "docx")
    return converted
