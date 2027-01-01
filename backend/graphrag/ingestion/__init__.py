"""Document ingestion: validate untrusted files, parse them into blocks, chunk deterministically."""

from __future__ import annotations

from ..config import Settings
from ..interfaces import Cache, IngestError, Parser
from .parser import DocumentParser

__all__ = ["IngestError", "make_parser"]


def make_parser(settings: Settings, cache: Cache) -> Parser:
    return DocumentParser(settings, cache)
