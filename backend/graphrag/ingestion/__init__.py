"""Document ingestion: validate untrusted files, parse them into blocks, chunk deterministically."""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..interfaces import Cache, IngestError, Parser

if TYPE_CHECKING:
    from ..config import Settings

__all__ = ["IngestError", "make_parser"]


def make_parser(settings: Settings, cache: Cache) -> Parser:
    from .parser import DocumentParser  # not at the top: the parsing child imports this package and needs only its parsers

    return DocumentParser(settings, cache)
