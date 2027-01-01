"""What was retrieved: quote checking against it, and packing it into a token budget."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..models import Assertion, Chunk, Evidence, RetrievalResult
from .text import sentences, terms


def tokens(text: str) -> int:
    return len(text) // 4 + 1  # estimate; no provider tokenizer is used


@dataclass
class Source:
    """One retrieved chunk. `text` is None when only quotes from it were retrieved (as evidence of an assertion)."""

    chunk_id: str
    document_id: str
    document_title: str
    page: int | None
    section: str | None
    kind: str = "text"
    text: str | None = None
    quotes: list[str] = field(default_factory=list)

    def pieces(self) -> list[str]:
        return sentences(self.text, self.kind) if self.text is not None else self.quotes


class Sources:
    """Everything retrieved for one question, by chunk id, in rank order."""

    def __init__(self, result: RetrievalResult):
        self.by_id: dict[str, Source] = {}
        for scored in result.chunks:
            self._add_chunk(scored.chunk, scored.document_title)
        for a in known_assertions(result):
            self.add_assertion(a)

    def _add_chunk(self, c: Chunk, title: str) -> None:
        self.by_id.setdefault(c.id, Source(c.id, c.document_id, title, c.page, c.section, c.kind, c.text))

    def add_assertion(self, a: Assertion) -> None:
        for e in a.evidence:
            self.add_evidence(e)

    def add_evidence(self, e: Evidence) -> None:
        # The graph store only keeps evidence whose quote is an exact substring of its chunk, so the quote stands for it.
        source = self.by_id.setdefault(e.chunk_id, Source(e.chunk_id, e.document_id, e.document_title, e.page, e.section))
        if e.quote not in source.quotes:
            source.quotes.append(e.quote)

    def locate(self, chunk_id: str, quote: str) -> str | None:
        """The exact original text matching the quote (whitespace may differ), or None."""
        source = self.by_id.get(chunk_id)
        words = quote.split()
        if source is None or not words:
            return None
        pattern = r"\s+".join(map(re.escape, words))
        # Whole words only: "art" must not be confirmed by "party".
        pattern = (
            (r"(?<!\w)" if re.match(r"\w", words[0]) else "") + pattern + (r"(?!\w)" if re.search(r"\w$", words[-1]) else "")
        )
        for text in [source.text] if source.text is not None else source.quotes:
            found = re.search(pattern, text)
            if found:
                # One or two words prove nothing, unless they are all there is (a table cell, a heading).
                whole = any(found.group().strip() == p.strip() for p in source.pieces())
                return found.group() if len(words) >= 3 or whole else None
        return None


def known_assertions(result: RetrievalResult) -> list[Assertion]:
    """Path assertions first, then the rest by rank, without repeats."""
    seen: dict[str, Assertion] = {}
    for a in [a for p in result.paths for a in p.assertions] + result.assertions:
        seen.setdefault(a.id, a)
    return list(seen.values())


@dataclass
class Block:
    source: Source
    parts: list[str]

    @property
    def text(self) -> str:
        return "\n".join(self.parts)


def pack(result: RetrievalResult, sources: Sources, budget: int) -> tuple[list[Block], list[Assertion]]:
    """Blocks (whole chunks or whole sentences) and the assertions whose evidence is in them, within the token budget."""
    blocks: dict[str, Block] = {}
    used: list[Assertion] = []
    left = budget
    for a in known_assertions(result):
        for e in a.evidence[:2]:
            block = blocks.get(e.chunk_id)
            present = block is not None and e.quote in block.parts
            # 30 per new block for its header line; the statement line of the assertion costs about as much as its names.
            price = (
                (0 if present else tokens(e.quote)) + (0 if block else 30) + tokens(a.subject + a.raw_predicate + a.object) + 10
            )
            if price > left:
                continue
            left -= price
            block = blocks.setdefault(e.chunk_id, Block(sources.by_id[e.chunk_id], []))
            if not present:
                block.parts.append(e.quote)
            if a not in used:
                used.append(a)
    wanted = terms(result.question)
    seen_text: set[str] = set()
    for scored in result.chunks:
        c = scored.chunk
        if c.sha256 in seen_text:
            continue
        seen_text.add(c.sha256)
        block = blocks.get(c.id)
        price = tokens(c.text) - (sum(map(tokens, block.parts)) if block else -30)
        if price <= left:
            left -= max(price, 0)
            blocks.setdefault(c.id, Block(sources.by_id[c.id], [])).parts = [c.text]
            continue
        if block is None:
            pieces = sentences(c.text, c.kind)
            chosen: set[int] = set()
            room = left - 30
            for i in sorted(range(len(pieces)), key=lambda i: -len(terms(pieces[i]) & wanted)):
                if tokens(pieces[i]) <= room and terms(pieces[i]) & wanted:
                    room -= tokens(pieces[i])
                    chosen.add(i)
            if chosen:
                blocks[c.id] = Block(sources.by_id[c.id], [pieces[i] for i in sorted(chosen)])
                left = room
    return list(blocks.values()), used
