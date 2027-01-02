"""Ingestion: every format, hostile inputs, the sandbox and chunk id stability. All fixtures are built here."""

import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import time
import tracemalloc
import zipfile

import docx
import openpyxl
import pptx
import pytest
from graphrag.config import Settings
from graphrag.ingestion import IngestError, child, make_parser, safety, sandbox, textual
from graphrag.ingestion.parser import IN_PROCESS_BYTES
from graphrag.ingestion.text import Out
from graphrag.models import Block, ParsedDocument
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib import colors
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas
from reportlab.platypus import Table, TableStyle

OCR = pytest.mark.skipif(shutil.which("tesseract") is None, reason="tesseract not installed")
SOFFICE = pytest.mark.skipif(shutil.which("soffice") is None or not sandbox.available(), reason="soffice or sandbox missing")


class MemoryCache:
    def __init__(self):
        self.data, self.calls = {}, []

    def get_or_compute(self, stage, key, compute, *, scope="", deps=(), ttl=None):
        k = json.dumps([stage, scope, key], sort_keys=True)
        self.calls.append((stage, key, tuple(deps)))
        if k in self.data:
            return json.loads(self.data[k]), True
        value = compute()
        self.data[k] = json.dumps(value)
        return value, False


def parser(**overrides):
    return make_parser(Settings(_env_file=None, **overrides), MemoryCache())


def run(tmp_path, name, data, **overrides):
    path = tmp_path / "upload.bin"
    path.write_bytes(data.encode() if isinstance(data, str) else data)
    p = parser(**overrides)
    doc, _ = p.parse(path, name)
    return doc, p.chunk("doc1", doc)


def fails(tmp_path, name, data, match, **overrides):
    with pytest.raises(IngestError, match=match) as error:
        run(tmp_path, name, data, **overrides)
    assert str(tmp_path) not in str(error.value)


def everything(doc):
    return "\n".join(b.text for b in doc.blocks)


def saved(obj, method="save"):
    buffer = io.BytesIO()
    getattr(obj, method)(buffer)
    return buffer.getvalue()


def docx_bytes():
    d = docx.Document()
    d.core_properties.author = "Ada Example"
    d.add_paragraph("Date: 5 March 2024")
    d.add_heading("Overview", 1)
    d.add_paragraph("Acme builds rockets.")
    d.add_heading("Staff", 2)
    table = d.add_table(rows=2, cols=2)
    for r, row in enumerate([["Name", "Role"], ["Grace", "Engineer"]]):
        for c, value in enumerate(row):
            table.cell(r, c).text = value
    d.add_paragraph("End.")  # LibreOffice loses a table that ends the body when writing the legacy format
    return saved(d)


def zip_bytes(entries):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in entries.items():
            z.writestr(name, data)
    return buffer.getvalue()


def patched_docx(**replace):
    with zipfile.ZipFile(io.BytesIO(docx_bytes())) as z:
        entries = {n: z.read(n) for n in z.namelist()}
    entries.update(replace)
    return zip_bytes(entries)


def text_image(text, size=(1000, 200)):
    image = Image.new("RGB", size, "white")
    ImageDraw.Draw(image).text((30, 60), text, fill="black", font=ImageFont.load_default(size=56))
    return image


def image_bytes(image, fmt):
    buffer = io.BytesIO()
    image.save(buffer, fmt)
    return buffer.getvalue()


def test_docx_structure_metadata_and_table(tmp_path):
    doc, chunks = run(tmp_path, "a.docx", docx_bytes())
    assert doc.metadata["author"] == "Ada Example" and doc.metadata["doc_date"] == "2024-03-05"
    table = next(b for b in doc.blocks if b.kind == "table")
    assert table.section == "Overview > Staff" and "Name: Grace; Role: Engineer" in table.text
    assert any(c.kind == "table" for c in chunks)


def test_text_pdf_with_ruled_table(tmp_path):
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer)
    c.setAuthor("Ada Example")
    c.drawString(72, 800, "Date: 2024-02-01")
    c.drawString(72, 780, "Acme Corporation is headquartered in Springfield.")
    table = Table([["City", "Staff"], ["Springfield", "40"]], style=TableStyle([("GRID", (0, 0), (-1, -1), 1, colors.black)]))
    table.wrapOn(c, 400, 200)
    table.drawOn(c, 72, 650)
    c.showPage()
    c.drawString(72, 800, "Second page text about Globex Industries.")
    c.save()
    doc, chunks = run(tmp_path, "a.pdf", buffer.getvalue())
    assert doc.metadata["pages"] == 2 and doc.metadata["doc_date"] == "2024-02-01" and doc.metadata["author"] == "Ada Example"
    assert "City: Springfield; Staff: 40" in everything(doc)
    assert "City Staff" not in everything(doc)
    assert {c.page for c in chunks} == {1, 2}
    fails(tmp_path, "a.pdf", buffer.getvalue(), "more pages", max_pages=1)


@OCR
def test_scanned_pdf_and_ocr_page_cap(tmp_path):
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(500, 100))
    for _ in range(2):
        c.drawImage(ImageReader(text_image("Invoice from Globex")), 0, 0, 500, 100)
        c.showPage()
    c.save()
    doc, _ = run(tmp_path, "scan.pdf", buffer.getvalue(), max_ocr_pages=1)
    assert "Globex" in everything(doc)
    assert {b.kind for b in doc.blocks} == {"ocr"} and {b.page for b in doc.blocks} == {1}
    assert "OCR page limit" in doc.warnings[0]


@OCR
@pytest.mark.parametrize("name,fmt", [("a.png", "PNG"), ("a.jpg", "JPEG"), ("a.tiff", "TIFF"), ("a.webp", "WEBP")])
def test_images(tmp_path, name, fmt):
    doc, chunks = run(tmp_path, name, image_bytes(text_image("Globex Industries"), fmt))
    assert "Globex" in everything(doc) and chunks[0].kind == "ocr"


def test_pixel_cap(tmp_path):
    fails(tmp_path, "big.png", image_bytes(Image.new("1", (8000, 6000)), "PNG"), "too many pixels")


def test_rendered_page_cap(tmp_path):
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=(1, 1_000_000_000))
    c.rect(0, 0, 1, 1)
    c.save()
    fails(tmp_path, "thin.pdf", buffer.getvalue(), "too large")


def test_child_output_is_not_trusted(tmp_path, monkeypatch):
    """A link, an oversized or malformed result, or one for a missing page image must not be followed or believed."""
    secret = tmp_path / "secret.json"
    secret.write_text('{"blocks": [{"text": "secret"}]}')
    data = image_bytes(text_image("x"), "PNG")
    for leave in (
        lambda work: os.symlink(secret, f"{work}/result.json"),
        lambda work: None,
        lambda work: open(f"{work}/result.json", "w").write("[" * 1000),
        lambda work: os.truncate(os.open(f"{work}/result.json", os.O_CREAT | os.O_WRONLY), 1 << 30),
        lambda work: open(f"{work}/result.json", "w").write('{"scans": [1]}'),
    ):
        monkeypatch.setattr(child.sandbox, "run", lambda argv, work, *a, leave=leave, **k: leave(work))
        fails(tmp_path, "a.png", data, "could not be parsed")


@pytest.mark.skipif(not sandbox.available(), reason="no sandbox here")
def test_parsing_child_reads_only_code(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    (tmp_path / "canary").write_text("canary")
    repo = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    probe = f"""
import os, sys
sys.path[:0] = sys.argv[1:]
import graphrag.ingestion.child
out = []
for path in ({str(tmp_path / "canary")!r}, {repo!r} + "/pyproject.toml", {repo!r} + "/data", "/root/.bashrc"):
    try: os.listdir(path) if path.endswith("data") else open(path).read(); out.append(path)
    except OSError: pass
open("result", "w").write(",".join(out) or "confined")
"""
    argv = [*child._CHILD[:-1], probe, *child._IMPORTS]
    sandbox.run(argv, str(work), 30, memory_mb=child.PARSE_MEMORY_MB, readable=(sys.base_prefix, *child._IMPORTS))
    assert (work / "result").read_text() == "confined"


def test_pptx(tmp_path):
    deck = pptx.Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = "Roadmap"
    slide.placeholders[1].text = "Launch Zephyr in May."
    table = slide.shapes.add_table(2, 2, 0, 0, 100, 100).table
    for r, row in enumerate([["Owner", "Item"], ["Grace", "Zephyr"]]):
        for c, value in enumerate(row):
            table.cell(r, c).text = value
    slide.notes_slide.notes_text_frame.text = "Mention the budget."
    doc, chunks = run(tmp_path, "a.pptx", saved(deck))
    assert "Owner: Grace; Item: Zephyr" in everything(doc) and "Mention the budget." in everything(doc)
    assert {(b.page, b.section) for b in doc.blocks} == {(1, "Roadmap")} and chunks[0].page == 1


def test_xlsx_and_far_cell(tmp_path):
    book = openpyxl.Workbook()
    book.active.title = "Staff"
    book.active.append(["Name", "Team"])
    book.active.append(["Grace", "Core"])
    book.create_sheet("Costs").append(["Item"])
    doc, _ = run(tmp_path, "a.xlsx", saved(book))
    assert doc.blocks[0].section == "Staff" and doc.blocks[0].page == 1 and "Name: Grace; Team: Core" in doc.blocks[0].text
    book.active["XFD1048000"] = "x"
    book.active["XFD1"] = "y"
    fails(tmp_path, "a.xlsx", saved(book), "more cells", max_chars=100_000)


def test_csv_txt_markdown_code(tmp_path):
    doc, _ = run(tmp_path, "a.csv", "name;city\nGrace;Paris\n")
    assert "name: Grace; city: Paris" in doc.blocks[0].text
    doc, _ = run(tmp_path, "notes.txt", "Date: January 2, 2025\r\n\r\nHel\u200blo\x00 Cafe\u0301.\r\n".encode("utf-16"))
    assert doc.blocks[-1].text == "Hello Café." and doc.metadata["doc_date"] == "2025-01-02" and doc.title == "notes"
    md = "# Top\n\nIntro text.\n\n## Sub\n\n- one\n- two\n\n```\nx = 1\n\ny = 2\n```\n\n| A | B |\n|---|---|\n| 1 | 2 |\n"
    doc, _ = run(tmp_path, "a.md", md)
    assert [b.kind for b in doc.blocks] == ["heading", "text", "heading", "list", "code", "table"]
    assert doc.blocks[4].text == "x = 1\n\ny = 2" and doc.blocks[5].section == "Top > Sub" and "A: 1; B: 2" in doc.blocks[5].text
    doc, chunks = run(tmp_path, "a.py", "def f():\n\n    return 1\n\n\ndef g():\n    return 2\n")
    assert [b.kind for b in doc.blocks] == ["code", "code"] and "    return 1" in chunks[0].text


def test_html_drops_script_style_hidden(tmp_path):
    html = """<!DOCTYPE html><html><head><title>Report</title><meta name="author" content="Ada"><style>.x{}</style></head>
    <body><h1>Main</h1><p>Visible <b>words</b>.</p><script>alert('SECRET1')</script><!-- SECRET2 -->
    <div hidden>SECRET3</div><span style="display: none">SECRET4</span>
    <table><tr><th>K</th><th>V</th></tr><tr><td>a</td><td>b</td></tr></table></body></html>"""
    doc, _ = run(tmp_path, "a.html", html)
    assert doc.title == "Report" and doc.metadata["author"] == "Ada"
    assert "Visible words." in everything(doc) and "SECRET" not in everything(doc)
    assert "K: a; V: b" in everything(doc) and doc.blocks[-1].section == "Main"
    run(tmp_path, "deep.html", "<div>" * 5000 + "deep")


def test_json_and_xml(tmp_path):
    doc, _ = run(tmp_path, "a.json", '{"date": "2024-01-31", "people": [{"name": "Grace", "age": 5}], "org": {"n": "Acme"}}')
    assert (
        doc.metadata["doc_date"] == "2024-01-31" and "name: Grace; age: 5" in everything(doc) and "org.n: Acme" in everything(doc)
    )
    doc, _ = run(tmp_path, "a.xml", '<r><person id="1"><name>Grace</name></person></r>')
    assert "person/name: Grace" in everything(doc) and "person@id: 1" in everything(doc)
    fails(tmp_path, "a.json", "{" * 10, "not valid JSON")
    fails(tmp_path, "a.json", "[" * 100_000 + "]" * 100_000, "JSON|nested")


@SOFFICE
def test_legacy_doc(tmp_path):
    (tmp_path / "src.docx").write_bytes(docx_bytes())
    subprocess.run(
        ["soffice", f"-env:UserInstallation=file://{tmp_path}/lo", "--headless", "--convert-to", "doc", "--outdir",
         str(tmp_path), str(tmp_path / "src.docx")], check=True, capture_output=True, timeout=90,
    )  # fmt: skip
    data = (tmp_path / "src.doc").read_bytes()
    doc, _ = run(tmp_path, "old.doc", data)
    assert "Acme builds rockets." in everything(doc) and "Name: Grace; Role: Engineer" in everything(doc)
    assert doc.media_type == "application/msword"


def test_doc_fails_closed_without_sandbox(tmp_path, monkeypatch):
    monkeypatch.setattr(sandbox, "available", lambda: False)
    ole = safety._OLE + "WordDocument".encode("utf-16-le")
    fails(tmp_path, "a.doc", ole, "sandboxed converter")


@pytest.mark.skipif(not sandbox.available(), reason="no sandbox here")
def test_sandbox_confines_network_files_env_and_time(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "canary-key")
    canary = tmp_path / "canary"
    canary.write_text("canary")
    work = tmp_path / "work"
    work.mkdir()
    probe = f"""
import os, socket
out = []
def attempt(name, f):
    try: f(); out.append(name)
    except OSError: pass
attempt("read", lambda: open({str(canary)!r}).read())
attempt("write", lambda: open("/var/tmp/graphrag-probe", "w"))
open({str(tmp_path / "x")!r}, "w")  # lands in the private /tmp, not on the host
attempt("parent-env", lambda: open("/proc/{os.getpid()}/environ").read())
attempt("net", lambda: socket.create_connection(("1.1.1.1", 53), 2))
if "OPENAI_API_KEY" in os.environ: out.append("env")
open("result", "w").write(",".join(out) or "confined")
"""
    sandbox.run(["/usr/bin/python3", "-I", "-c", probe], str(work), 20)
    assert (work / "result").read_text() == "confined"
    assert not (tmp_path / "x").exists()
    with pytest.raises(IngestError, match="too long"):
        sandbox.run(["sleep", "30"], str(work), 1)


@pytest.mark.parametrize(
    "name,data,match",
    [
        ("a.txt", b"", "empty"),
        ("a.exe", b"MZ", "not supported"),
        ("a.pdf", b"MZ\x90\x00 not a pdf", "does not match"),
        ("a.txt", b"%PDF-1.4 x", "does not match"),
        ("a.png", b"\xff\xd8\xff\xe0 jpeg", "does not match"),
        ("a.md", b"\x7fELF\x02\x01\x00\x00", "does not match"),
        ("a.docx", b"plain text", "corrupt"),
        ("a.docx", zip_bytes({"hello.txt": "x"}), "does not match"),
        ("a.pdf", b"%PDF-1.7\ngarbage", "corrupt"),
        ("a.xml", b"<a><b></a>", "not valid XML"),
        ("a.xml", b'<!DOCTYPE a [<!ENTITY x SYSTEM "file:///etc/passwd">]><a>&x;</a>', "DTD"),
    ],
)
def test_rejected(tmp_path, name, data, match):
    fails(tmp_path, name, data, match)


def test_oversize(tmp_path):
    fails(tmp_path, "a.txt", b"a" * (1024 * 1024 + 1), "upload limit", max_upload_mb=1)
    fails(tmp_path, "a.txt", b"abc " * 100, "more text", max_chars=50)


def test_zip_attacks(tmp_path):
    fails(tmp_path, "bomb.docx", patched_docx(**{"word/media/zeros.bin": b"\0" * (50 << 20)}), "expands too much")
    fails(tmp_path, "a.docx", patched_docx(**{"../../evil.xml": "<a/>"}), "unsafe paths")
    fails(tmp_path, "a.docx", patched_docx(**{"/abs.xml": "<a/>"}), "unsafe paths")
    fails(tmp_path, "a.docx", patched_docx(**{"word/media/in.bin": zip_bytes({"a": "b"})}), "Nested archives")
    fails(tmp_path, "a.docx", patched_docx(**{f"word/m/{i}": "" for i in range(2001)}), "too many entries")
    run(tmp_path, "chart.docx", patched_docx(**{"word/embeddings/chart.xlsx": zip_bytes({"a": "b"})}))


def test_lying_zip_header(tmp_path):
    data = bytearray(patched_docx(**{"word/media/z.bin": b"\0" * (5 << 20)}))
    real, fake = (5 << 20).to_bytes(4, "little"), (10).to_bytes(4, "little")
    assert data.count(real) >= 2
    fails(tmp_path, "a.docx", bytes(data).replace(real, fake), "corrupt or unsafe")


@pytest.mark.parametrize("encoding", ["utf-8", "utf-16"])
def test_ooxml_xxe(tmp_path, encoding):
    canary = tmp_path / "canary"
    canary.write_text("TOPSECRET")
    xml = (
        f'<?xml version="1.0" encoding="{encoding}"?><!DOCTYPE d [<!ENTITY x SYSTEM "file://{canary}">]>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body><w:p><w:r><w:t>&x;</w:t></w:r></w:p></w:body></w:document>"
    ).encode(encoding)
    for part in ("word/document.xml", "word/other.bin"):
        fails(tmp_path, "a.docx", patched_docx(**{part: xml}), "DTD")


def test_cache_and_validate(tmp_path):
    path = tmp_path / "f"
    path.write_text("Hello there.")
    p = parser()
    assert p.validate(path, "a.txt") == "text/plain"
    first, hit1 = p.parse(path, "first.txt")
    second, hit2 = p.parse(path, "../../second.txt")
    assert (hit1, hit2) == (False, True) and (first.title, second.title) == ("first", "second")
    stage, key, deps = p.cache.calls[0]
    assert stage == "parse" and {"sha256", "parser", "parser_version", "limits", "extension"} <= key.keys()
    assert deps == (f"sha:{key['sha256']}",)


def paragraphs(edit=None):
    out = []
    for i in range(60):
        text = " ".join(f"Sentence {j} of paragraph {i} mentions item {i * 100 + j}." for j in range(3 + i % 4))
        out.append(text + (f" {edit}" if edit and i == 5 else ""))
    return out


def test_chunk_ids_survive_an_edit(tmp_path):
    _, before = run(tmp_path, "a.txt", "\n\n".join(paragraphs()))
    _, again = run(tmp_path, "a.txt", "\n\n".join(paragraphs()))
    _, after = run(tmp_path, "a.txt", "\n\n".join(paragraphs("A new sentence was added here with several extra words in it.")))
    assert before == again
    old, new = {c.id for c in before}, {c.id for c in after}
    assert len(before) > 8 and len(old - new) <= 3 and len(new - old) <= 3
    assert [c.ordinal for c in before] == list(range(len(before)))
    assert all(c.token_count <= 220 * 1.2 for c in before)


def test_chunking_rules():
    p = parser(chunk_tokens=40)

    def chunk(*blocks):
        return p.chunk(
            "d", ParsedDocument(title="t", media_type="text/plain", blocks=list(blocks), parser="txt", parser_version="1")
        )

    long = " ".join(f"Dr. Smith wrote report number {i} today." for i in range(30))
    chunks = chunk(Block(text=long))
    assert all(c.text.startswith("Dr. Smith") and c.text.endswith("today.") for c in chunks)
    assert all(b.text.startswith(a.text.rsplit("Dr.", 1)[1].join(["Dr.", ""])) for a, b in zip(chunks, chunks[1:], strict=False))

    table = "Columns: A; B\n" + "\n".join(f"A: {i}; B: some value here" for i in range(40))
    rows = chunk(Block(text=table, kind="table"))
    assert len(rows) > 1 and all(c.text.startswith("Columns: A; B\nA: ") for c in rows)

    split = chunk(Block(text="One.", page=1, section="x"), Block(text="Two.", page=2, section="x"))
    assert [(c.page, c.page_end) for c in split] == [(1, 1), (2, 2)]
    titled = chunk(Block(text="Top", kind="heading", section="Top"), Block(text="Body.", section="Top > Sub"))
    assert [c.text for c in titled] == ["Top\n\nBody."]
    twins = chunk(Block(text="Same.", section="a"), Block(text="Same.", section="b"))
    assert twins[0].sha256 == twins[1].sha256 and twins[0].id != twins[1].id
    assert all(len(c.text) <= 2000 for c in chunk(Block(text="x" * 10_000)))


def test_small_plain_text_stays_in_the_server_and_everything_else_does_not(tmp_path, monkeypatch):
    def refuse(*a, **k):
        raise IngestError("a child was started")

    monkeypatch.setattr(child.sandbox, "run", refuse)
    run(tmp_path, "a.txt", "Short.")
    run(tmp_path, "a.md", "# Short")
    fails(tmp_path, "a.txt", "word " * 2000, "child was started")
    for name, data in (("a.csv", "a\n1"), ("a.html", "<p>x"), ("a.xml", "<a/>"), ("a.json", "1"), ("a.py", "x = 1")):
        fails(tmp_path, name, data, "child was started")
    fails(tmp_path, "a.docx", docx_bytes(), "child was started")


def test_in_process_text_uses_bounded_memory_and_time(tmp_path):
    """The worst shapes found at the size limit: a wide table header repeated per row, many tiny blocks, backtracking."""
    size = IN_PROCESS_BYTES
    shapes = ["h" * (size // 2) + "|b\n--|--\n" + "x|\n" * (size // 6), "a\n\n" * (size // 3), "[" * size, "**a " * (size // 4)]
    for text in shapes:
        tracemalloc.start()
        started = time.perf_counter()
        with contextlib.suppress(IngestError):  # the wide table ends at the text limit
            textual.parse_markdown(text.encode(), Out(5_000_000))
        peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        assert time.perf_counter() - started < 3 and peak < 50 << 20


def test_block_limits_apply_to_what_the_child_returns():
    out = Out(10)
    for block in (Block(text=" padded "), Block(text="x", section="two\nlines"), Block(text="z\x00")):
        with pytest.raises(IngestError, match="could not be parsed"):
            out.accept(block)
    out.accept(Block(text="fine", section="cut after a space "))
    assert out.blocks[0].section.endswith(" ")
    with pytest.raises(IngestError, match="more text"):
        out.accept(Block(text="x" * 7))
