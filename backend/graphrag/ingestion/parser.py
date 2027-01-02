"""The Parser implementation: read once, check, parse through the cache, chunk."""

from __future__ import annotations

import hashlib
from pathlib import Path, PurePosixPath

from ..config import Settings
from ..interfaces import Cache, IngestError
from ..models import Chunk, ParsedDocument
from . import child, office, pdf, safety, textual
from .chunking import chunk_document
from .text import Out, clean

# Part of every parse cache key: bump when parser output changes.
PARSER_VERSION = "2"
# Plain text and Markdown up to this size are parsed in the server: a child process takes many times longer. Their memory
# is then bounded by the size (a few tens of MB at most); the regular expressions are quadratic, so it is kept small.
IN_PROCESS_BYTES = 8192


class DocumentParser:
    def __init__(self, settings: Settings, cache: Cache):
        self.settings = settings
        self.cache = cache

    def _read(self, path: Path, filename: str) -> tuple[bytes, str, str]:
        """Read at most limit+1 bytes once, so that what is checked is exactly what is parsed."""
        limit = self.settings.max_upload_mb * 1024 * 1024
        try:
            with open(path, "rb") as handle:
                data = handle.read(limit + 1)
        except OSError:
            raise IngestError("The file could not be read.") from None
        kind, media = safety.check(data, filename, limit)
        return data, kind, media

    def validate(self, path: Path, filename: str) -> str:
        return self._read(path, filename)[2]

    def parse(self, path: Path, filename: str) -> tuple[ParsedDocument, bool]:
        data, kind, media = self._read(path, filename)
        s = self.settings
        digest = hashlib.sha256(data).hexdigest()
        key = {
            "sha256": digest,
            "parser": kind,
            "parser_version": PARSER_VERSION,
            "limits": [s.max_upload_mb, s.max_pages, s.max_ocr_pages, s.max_chars],
            "extension": safety.extension(filename),
        }
        value, hit = self.cache.get_or_compute(
            "parse", key, lambda: self._parse(data, kind, media).model_dump(mode="json"), deps=[f"sha:{digest}"]
        )
        parsed = ParsedDocument.model_validate(value)
        if not parsed.title:  # the name is not part of the cache key, so the fallback title is filled in here
            stem = PurePosixPath(filename.replace("\\", "/")).stem
            parsed.title = " ".join(clean(stem).split())[:300] or "Untitled"
        return parsed, hit

    def _parse(self, data: bytes, kind: str, media: str) -> ParsedDocument:
        s = self.settings
        out = Out(s.max_chars)
        try:
            if kind == "pdf":
                pdf.parse_pdf(data, out, s.max_pages, s.max_ocr_pages)
            elif kind == "image":
                pdf.parse_image(data, media, out, s.max_pages, s.max_ocr_pages)
            elif kind == "doc":
                child.parse("docx", media, office.convert_doc(data, out), out, s.max_pages)
            elif kind in ("txt", "markdown") and len(data) <= IN_PROCESS_BYTES:
                getattr(textual, f"parse_{kind}")(data, out)
            else:
                child.parse(kind, media, data, out, s.max_pages)
        except IngestError:
            raise
        except Exception:
            # library messages can contain paths or document text
            raise IngestError("The file could not be parsed; it may be corrupt or unsupported.") from None
        if not out.blocks:
            out.warnings.append("No text was found in the file.")
        title = str(out.meta.pop("title", ""))
        return ParsedDocument(
            title=title, media_type=media, blocks=out.blocks, metadata=out.meta, parser=kind,
            parser_version=PARSER_VERSION, warnings=out.warnings,
        )  # fmt: skip

    def chunk(self, document_id: str, parsed: ParsedDocument) -> list[Chunk]:
        return chunk_document(document_id, parsed, self.settings.chunk_tokens, self.settings.chunk_overlap_sentences)
