"""Checks on raw bytes, run before any parser sees them: extension allowlist, signature, zip limits. Nothing here decodes
an image or a PDF: that happens only in the parsing child (child.py)."""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import PurePosixPath
from xml.parsers import expat

from defusedxml import ElementTree

from ..interfaces import IngestError

MAX_ENTRIES = 2000
MAX_INFLATED = 200 * 1024 * 1024
MAX_RATIO = 100
MAX_NAMES = 10_000  # distinct element and attribute names in one part; expat keeps every one in memory
MAX_TYPES = 1024 * 1024  # [Content_Types].xml is the one part the server builds a tree from

CODE_EXTENSIONS = frozenset(
    "py js jsx mjs ts tsx java kt go rs c h cc cpp hpp cs rb php swift scala sh sql r lua dart css scss vue svelte "
    "yaml yml toml".split()
)
_OOXML = "application/vnd.openxmlformats-officedocument."
# extension -> (kind, media type)
TYPES: dict[str, tuple[str, str]] = {
    "pdf": ("pdf", "application/pdf"),
    "docx": ("docx", _OOXML + "wordprocessingml.document"),
    "doc": ("doc", "application/msword"),
    "pptx": ("pptx", _OOXML + "presentationml.presentation"),
    "xlsx": ("xlsx", _OOXML + "spreadsheetml.sheet"),
    "csv": ("csv", "text/csv"),
    "txt": ("txt", "text/plain"),
    "md": ("markdown", "text/markdown"),
    "markdown": ("markdown", "text/markdown"),
    "html": ("html", "text/html"),
    "htm": ("html", "text/html"),
    "json": ("json", "application/json"),
    "xml": ("xml", "application/xml"),
    "png": ("image", "image/png"),
    "jpg": ("image", "image/jpeg"),
    "jpeg": ("image", "image/jpeg"),
    "tif": ("image", "image/tiff"),
    "tiff": ("image", "image/tiff"),
    "webp": ("image", "image/webp"),
    **{e: ("code", "text/x-source") for e in CODE_EXTENSIONS},
}
_IMAGE_SIGNATURES = {
    "image/png": rb"\x89PNG\r\n\x1a\n",
    "image/jpeg": rb"\xff\xd8\xff",
    "image/tiff": rb"II[*+]\0|MM\0[*+]",
    "image/webp": rb"(?s:RIFF....WEBP)",
}
_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_BINARY = (b"PK\x03\x04", b"%PDF-", b"\x7fELF", _OLE, b"\x89PNG", b"\xff\xd8\xff", b"GIF8", b"\x1f\x8b", b"7z\xbc\xaf", b"Rar!")
_MISMATCH = "The file content does not match its extension."


def extension(filename: str) -> str:
    return PurePosixPath(filename.replace("\\", "/")).suffix.lower().lstrip(".")


def decode(data: bytes) -> tuple[str, bool]:
    """Return (text, used the cp1252 fallback)."""
    try:
        if data.startswith((b"\xff\xfe", b"\xfe\xff")):
            return data.decode("utf-16"), False
        try:
            return data.decode("utf-8-sig"), False
        except UnicodeDecodeError:
            return data.decode("cp1252"), True
    except UnicodeDecodeError:
        raise IngestError("The file is not readable text.") from None


def check(data: bytes, filename: str, max_bytes: int) -> tuple[str, str]:
    """Return (kind, media type) or raise."""
    if not data:
        raise IngestError("The file is empty.")
    if len(data) > max_bytes:
        raise IngestError("The file is larger than the upload limit.")
    ext = extension(filename)
    if ext not in TYPES:
        raise IngestError("This file type is not supported.")
    kind, media = TYPES[ext]
    if kind == "pdf":
        if b"%PDF-" not in data[:1024]:
            raise IngestError(_MISMATCH)
    elif kind == "doc":
        if not data.startswith(_OLE) or "WordDocument".encode("utf-16-le") not in data:
            raise IngestError(_MISMATCH)
    elif kind in ("docx", "pptx", "xlsx"):
        check_ooxml(data, kind)
    elif kind == "image":
        if not re.match(_IMAGE_SIGNATURES[media], data):
            raise IngestError(_MISMATCH)
    else:
        _check_text(data, kind)
    return kind, media


def _check_text(data: bytes, kind: str) -> None:
    utf16 = data.startswith((b"\xff\xfe", b"\xfe\xff"))
    if data.startswith(_BINARY) or (not utf16 and b"\0" in data[:65536]):
        raise IngestError(_MISMATCH)
    text = decode(data)[0][:65536]
    if sum(c < " " and c not in "\t\n\r\f\x1b" for c in text) > len(text) // 20:
        raise IngestError(_MISMATCH)
    head = text.lstrip()[:1]
    if (kind == "xml" and head != "<") or (kind == "json" and head not in tuple('{["-0123456789tfn')):
        raise IngestError(_MISMATCH)


def check_ooxml(data: bytes, kind: str) -> None:
    """Inflate every entry and count the bytes actually produced; reject unsafe names, bombs, nesting and DTDs."""
    main = {"docx": "word/document.xml", "pptx": "ppt/presentation.xml", "xlsx": "xl/workbook.xml"}[kind]
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            if len(entries) > MAX_ENTRIES:
                raise IngestError("The archive inside the file has too many entries.")
            names = {e.filename for e in entries}
            if main not in names or "[Content_Types].xml" not in names:
                raise IngestError(_MISMATCH)
            for entry in entries:
                _check_name(entry)
            total = _inspect(archive, archive.getinfo("[Content_Types].xml"), True, 0)
            if total > MAX_TYPES:
                raise IngestError("The file expands too much to be processed safely.")
            types = ElementTree.fromstring(archive.read("[Content_Types].xml"), forbid_dtd=True)
            xml_ext, xml_parts = {"xml", "rels"}, set()
            for item in types:
                if item.get("ContentType", "").lower().endswith(("+xml", "/xml")):
                    xml_ext.add(item.get("Extension", "xml").lower())
                    xml_parts.add(item.get("PartName", "").lstrip("/").lower())
            for entry in entries:
                name = entry.filename.lower()
                is_xml = name.rsplit(".", 1)[-1] in xml_ext or name in xml_parts
                total = _inspect(archive, entry, is_xml, total)
            if total > 20 * 1024 * 1024 and total > MAX_RATIO * len(data):
                raise IngestError("The file expands too much to be processed safely.")
    except IngestError:
        raise
    except Exception:
        raise IngestError("The file is corrupt or unsafe and could not be opened.") from None


def _check_name(entry: zipfile.ZipInfo) -> None:
    name = entry.orig_filename
    if name.startswith("/") or "\\" in name or ".." in name.split("/") or re.match(r"[A-Za-z]:", name):
        raise IngestError("The archive inside the file contains unsafe paths.")
    if entry.flag_bits & 1:
        raise IngestError("Encrypted files are not supported.")


def _inspect(archive: zipfile.ZipFile, entry: zipfile.ZipInfo, is_xml: bool, total: int) -> int:
    # Office stores chart data as a workbook under */embeddings/; no parser here ever opens those.
    embedded = "/embeddings/" in entry.filename
    parser = None
    size = 0
    with archive.open(entry) as stream:
        while block := stream.read(65536):
            if size == 0:
                if not embedded and block.startswith((b"PK\x03\x04", b"7z\xbc\xaf", b"Rar!", b"\x1f\x8b")):
                    raise IngestError("Nested archives are not supported.")
                looks_xml = block.lstrip(b"\xef\xbb\xbf\xff\xfe\0 \t\r\n").startswith(b"<")
                if is_xml or looks_xml:
                    parser = expat.ParserCreate()
                    parser.StartDoctypeDeclHandler = _forbid_dtd
                    parser.StartElementHandler = _count_names()
            size += len(block)
            total += len(block)
            if total > MAX_INFLATED or (size > 1 << 20 and size > MAX_RATIO * max(entry.compress_size, 1)):
                raise IngestError("The file expands too much to be processed safely.")
            parser = _feed(parser, block, False, is_xml)
    _feed(parser, b"", True, is_xml)
    return total


def _forbid_dtd(*_: object) -> None:
    raise IngestError("XML with a DTD or entity declarations is not allowed.")


def _count_names():
    names: set[str] = set()

    def start(name: str, attributes: dict[str, str]) -> None:
        names.add(name)
        names.update(attributes)
        if len(names) > MAX_NAMES:
            raise IngestError("The file expands too much to be processed safely.")

    return start


def _feed(parser, block: bytes, final: bool, strict: bool):
    if parser is None:
        return None
    try:
        parser.Parse(block, final)
    except expat.ExpatError:
        if strict:  # a declared XML part we cannot check must not reach another XML parser
            raise IngestError("The file contains malformed XML.") from None
        return None  # e.g. VML drawings, which are often not well formed
    return parser
