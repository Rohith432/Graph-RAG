"""Deterministic chunking with boundaries and ids that survive unrelated edits.

A chunk closes when the next unit would not fit, or, once half full, at a unit whose own hash marks it as a boundary.
Hash boundaries depend on content only, so after an edit the chunking falls back into step instead of shifting to the end.
"""

from __future__ import annotations

import hashlib
import re
from typing import NamedTuple

from ..models import Block, Chunk, ParsedDocument

_MAX_UNIT_CHARS = 2000
_SENTENCE_END = re.compile(r"(?:(?<=[.!?])|(?<=[.!?][\"')\]”’]))\s+(?=[\"'(\[“‘]?[^a-z\s])|(?<=[。！？])")
_ABBREVIATION = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|Prof|Sr|Jr|St|vs|etc|e\.g|i\.e|cf|No|Fig|Inc|Ltd|Co|Corp)|\b[A-Z])\.$")


class Unit(NamedTuple):
    text: str
    sep: str  # what joins it to the previous unit
    ends_block: bool
    page: int | None
    section: str | None
    kind: str


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def estimate_tokens(text: str) -> int:
    return max(1, round(len(text.split()) * 1.3), len(text) // 8)


def sentences(text: str) -> list[str]:
    found: list[str] = []
    for part in _SENTENCE_END.split(text):
        if found and _ABBREVIATION.search(found[-1]):
            found[-1] += " " + part
        elif part.strip():
            found.append(part.strip())
    return found


def _pieces(text: str, limit: int) -> list[str]:
    """Break one over-long sentence or line at spaces (or anywhere, if there are none)."""
    if estimate_tokens(text) <= limit and len(text) <= _MAX_UNIT_CHARS:
        return [text]
    out: list[str] = []
    current: list[str] = []
    chars = words = 0
    for word in text.split(" "):
        for part in (word[i : i + _MAX_UNIT_CHARS] for i in range(0, len(word) or 1, _MAX_UNIT_CHARS)):
            if current and (round((words + 1) * 1.3) > limit or chars + len(part) > min(_MAX_UNIT_CHARS, limit * 8)):
                out.append(" ".join(current))
                current, chars, words = [], 0, 0
            current.append(part)
            chars += len(part) + 1
            words += 1
    out.append(" ".join(current))
    return [p for p in out if p.strip()]


def _units(block: Block, limit: int) -> list[Unit]:
    by_line = block.kind in ("code", "table", "list")
    lines = block.text.split("\n")
    if block.kind == "table":
        lines = lines[1:] or lines  # the header is added to every chunk by the caller
    parts: list[tuple[str, str]] = []
    for line in lines if by_line else [block.text]:
        pieces = [line] if by_line else sentences(" ".join(line.split()))
        for n, sentence in enumerate(pieces):
            for m, piece in enumerate(_pieces(sentence, limit)):
                parts.append((piece, "\n" if by_line and n == 0 and m == 0 else " "))
    return [
        Unit(text, "\n\n" if i == 0 else sep, i == len(parts) - 1, block.page, block.section, block.kind)
        for i, (text, sep) in enumerate(parts)
    ]


def _is_anchor(unit: Unit) -> bool:
    value = int(_hash(unit.text)[:8], 16)
    return value % (2 if unit.ends_block and unit.kind not in ("table", "code") else 8) == 0


def _pack(units: list[Unit], limit: int, overlap: int) -> list[list[Unit]]:
    chunks: list[list[Unit]] = []
    current: list[Unit] = []
    tokens = fresh = 0
    for unit in units:
        size = estimate_tokens(unit.text)
        if fresh and tokens + size > limit:
            chunks.append(current)
            current, fresh = _carry(current, overlap), 0
            tokens = sum(estimate_tokens(u.text) for u in current)
        if not fresh and tokens + size > limit:  # the overlap itself does not fit
            current, tokens = [], 0
        current.append(unit)
        tokens += size
        fresh += 1
        if tokens >= limit // 2 and _is_anchor(unit):
            chunks.append(current)
            current, fresh = _carry(current, overlap), 0
            tokens = sum(estimate_tokens(u.text) for u in current)
    if fresh:
        chunks.append(current)
    return chunks


def _carry(done: list[Unit], overlap: int) -> list[Unit]:
    """Overlap only where a cut fell inside a paragraph; at paragraph breaks it would just spread edits."""
    last = done[-1]
    if not overlap or last.ends_block or last.kind not in ("text", "ocr"):
        return []
    return done[-overlap:]


def _join(units: list[Unit]) -> str:
    return "".join((u.sep if i else "") + u.text for i, u in enumerate(units))


def _runs(blocks: list[Block]) -> list[list[Block]]:
    """Consecutive blocks that may share a chunk. Each table is alone; code does not mix with prose."""
    runs: list[list[Block]] = []
    for block in blocks:
        previous = runs[-1][-1] if runs else None
        headings_only = bool(runs) and all(b.kind == "heading" for b in runs[-1])
        if (
            previous is not None
            and "table" not in (block.kind, previous.kind)
            and (block.kind == "code") == (previous.kind == "code")
            and (
                (block.section, block.page) == (previous.section, previous.page)
                or (headings_only and block.page == previous.page)
            )
        ):
            runs[-1].append(block)
        else:
            runs.append([block])
    return runs


def chunk_document(document_id: str, parsed: ParsedDocument, limit: int, overlap: int) -> list[Chunk]:
    chunks: list[Chunk] = []
    seen: dict[str, int] = {}
    for run in _runs(parsed.blocks):
        header = run[0].text.split("\n", 1)[0] if run[0].kind == "table" else ""
        room = max(limit - (estimate_tokens(header) if header else 0), limit // 2, 1)
        units = [u for block in run for u in _units(block, room)]
        for group in _pack(units, room, overlap):
            text = _join(group)
            if header and text != header:
                text = f"{header}\n{text}"
            digest = _hash(text)
            seen[digest] = seen.get(digest, 0) + 1
            kinds = {u.kind for u in group}
            pages = [u.page for u in group if u.page is not None]
            chunks.append(
                Chunk(
                    id=_hash(f"{document_id}\0{digest}\0{seen[digest]}")[:32],
                    document_id=document_id,
                    ordinal=len(chunks),
                    text=text,
                    sha256=digest,
                    page=min(pages) if pages else None,
                    page_end=max(pages) if pages else None,
                    section=group[-1].section,
                    kind=kinds.pop() if len(kinds) == 1 else "text",
                    token_count=estimate_tokens(text),
                )
            )
    return chunks
