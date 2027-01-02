"""Untrusted content is parsed in a child process (`main`) with memory, CPU and time limits and no network, started
through sandbox.py. It gets the file and a JSON request in a work directory and leaves JSON (for scans, also PNG files)
there. The server treats what comes back as untrusted too.
"""

from __future__ import annotations

import json
import os
import sys
import sysconfig
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, Field

from ..interfaces import IngestError
from ..models import Block
from . import sandbox
from .text import MAX_BLOCKS, Out

PARSE_TIMEOUT_S = 600
PARSE_MEMORY_MB = 1536
CORRUPT = "The file could not be parsed; it may be corrupt or unsupported."
_OVER_LIMIT = "The file is corrupt or needs more memory or time than the limit allows."
# The base interpreter without site, so that the child needs no access to the virtual environment's own directory.
_CHILD = [os.path.realpath(sys.executable), "-I", "-S", "-c",
          "import sys; sys.path[:0] = sys.argv[1:]; from graphrag.ingestion.child import main; main()"]  # fmt: skip
_IMPORTS = tuple(dict.fromkeys(
    [str(Path(__file__).resolve().parents[2]), *(os.path.realpath(sysconfig.get_path(k)) for k in ("purelib", "platlib"))]
))  # fmt: skip

_Short = Annotated[str, Field(max_length=300)]


class Extracted(BaseModel):
    """What the child returns. `scans` are the pages left as PAGE.png for OCR, in order."""

    error: _Short | None = None
    meta: dict[Literal["title", "author", "created", "modified", "doc_date", "pages"], _Short | int] = {}
    warnings: list[_Short] = Field([], max_length=10_000)
    blocks: list[Block] = Field([], max_length=MAX_BLOCKS)
    scans: list[int] = Field([], max_length=10_000)


def _take(found: Extracted, work: str, out: Out) -> None:
    if found.scans:
        raise IngestError(CORRUPT)
    out.meta.update(found.meta)
    out.warnings += found.warnings
    for block in found.blocks:
        out.accept(block)


def parse(
    kind: str, media: str, data: bytes, out: Out, max_pages: int, max_ocr_pages: int = 0,
    take: Callable[[Extracted, str, Out], None] = _take,
) -> None:  # fmt: skip
    """`take` moves the child's result into `out` while its work directory still exists."""
    with tempfile.TemporaryDirectory(prefix="graphrag-parse-") as work:
        Path(work, "input").write_bytes(data)
        request = {"kind": kind, "media": media, "max_pages": max_pages, "max_ocr_pages": max_ocr_pages,
                   "max_chars": out.chars_left}  # fmt: skip
        Path(work, "request.json").write_text(json.dumps(request))
        sandbox.run(
            [*_CHILD, *_IMPORTS], work, min(PARSE_TIMEOUT_S, out.seconds_left()), memory_mb=PARSE_MEMORY_MB,
            cpu_s=PARSE_TIMEOUT_S, readable=(sys.base_prefix, *_IMPORTS), failure=_OVER_LIMIT,
        )  # fmt: skip
        raw = result_file(work, "result.json", 4 * out.chars_left + (16 << 20))
        try:
            found = Extracted.model_validate_json(raw)
        except ValueError:
            raise IngestError(CORRUPT) from None
        if found.error:
            raise IngestError(found.error)
        take(found, work, out)


def result_file(work: str, name: str, limit: int) -> bytes:
    """Read a file left by a confined program. A link could point anywhere on this side, so it is refused."""
    path = Path(work, name)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > limit:
        raise IngestError(CORRUPT)
    return path.read_bytes()


# ---------- child side ----------
def _extract(request: dict, data: bytes, out: Out) -> list[int]:
    """Imports are per kind: they are most of the time a small file takes."""
    kind, max_pages = request["kind"], request["max_pages"]
    if kind in ("pdf", "image"):
        from . import pdf

        return pdf.extract(data, request["media"], out, max_pages, request["max_ocr_pages"])
    if kind in ("docx", "pptx", "xlsx"):
        from . import office

        if kind == "docx":
            office.parse_docx(data, out)
        elif kind == "pptx":
            office.parse_pptx(data, out, max_pages)
        else:
            office.parse_xlsx(data, out, max_pages, request["max_chars"])
    else:
        from . import textual

        getattr(textual, f"parse_{kind}")(data, out)
    return []


def main() -> None:
    """Entry point of the child process; the work directory is the current one."""
    try:
        request = json.loads(Path("request.json").read_text())
        out = Out(request["max_chars"])
        scans = _extract(request, Path("input").read_bytes(), out)
        result = Extracted(meta=out.meta, warnings=out.warnings, blocks=out.blocks, scans=scans)
    except IngestError as error:
        result = Extracted(error=str(error))
    except MemoryError:
        result = Extracted(error=_OVER_LIMIT)
    except Exception:  # library messages can contain paths or document text
        result = Extracted(error=CORRUPT)
    Path("result.json").write_text(result.model_dump_json(), encoding="utf-8")
