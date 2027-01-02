"""Text normalisation, block collection under the character cap, and date recognition."""

from __future__ import annotations

import re
import time
import unicodedata
from datetime import date

from ..interfaces import IngestError
from ..models import Block

DOCUMENT_TIMEOUT_S = 900  # wall time for one document, all steps together
MAX_BLOCKS = 200_000  # each costs the server about 1 KB whatever its length
_TOO_MUCH = "The document contains more text than the limit allows."

_NEWLINES = re.compile("\r\n|[\r\x0b\x0c\x85\u2028\u2029]")
_MONTHS = "january february march april may june july august september october november december".split()
_MONTH = "(" + "|".join(_MONTHS) + "|" + "|".join(m[:3] for m in _MONTHS) + r")\.?"
_DATE_LINE = re.compile(r"^[ \t>*_-]*(?:document |publication )?date[*_ \t]*:[*_ \t]*(.+?)[*_ \t]*$", re.I | re.M)


def clean(text: str) -> str:
    """Newlines normalised, control and zero-width (format) characters and lone surrogates dropped, NFC."""
    text = _NEWLINES.sub("\n", text)
    text = "".join(c for c in text if c in "\n\t" or unicodedata.category(c) not in ("Cc", "Cf", "Cs"))
    return unicodedata.normalize("NFC", text)


def iso_date(value: str) -> str | None:
    """A full, unambiguous date only: 2024-03-05, 5 March 2024 or March 5, 2024."""
    value = value.strip().lower()
    try:
        if m := re.match(r"(\d{4})-(\d\d)-(\d\d)(?!\d)", value):
            return date(*map(int, m.groups())).isoformat()
        if m := re.match(rf"(\d{{1,2}})(?:st|nd|rd|th)? {_MONTH},? (\d{{4}})\b", value):
            day, month, year = m.groups()
        elif m := re.match(rf"{_MONTH} (\d{{1,2}})(?:st|nd|rd|th)?,? (\d{{4}})\b", value):
            month, day, year = m.groups()
        else:
            return None
        return date(int(year), [x[:3] for x in _MONTHS].index(month[:3]) + 1, int(day)).isoformat()
    except ValueError:
        return None


def date_line(text: str) -> str | None:
    for match in _DATE_LINE.finditer(text[:3000]):
        if found := iso_date(match.group(1)):
            return found
    return None


class Out:
    """Collects blocks, metadata and warnings for one document, within its character and time limits."""

    def __init__(self, max_chars: int):
        self.blocks: list[Block] = []
        self.meta: dict[str, object] = {}
        self.warnings: list[str] = []
        self._left = max_chars
        self._deadline = time.monotonic() + DOCUMENT_TIMEOUT_S

    @property
    def chars_left(self) -> int:
        return self._left

    def seconds_left(self) -> float:
        left = self._deadline - time.monotonic()
        if left <= 0:
            raise IngestError("Processing the file took too long.")
        return left

    def add(self, text: str, kind: str = "text", page: int | None = None, section: str | None = None) -> None:
        self.seconds_left()
        text = clean(text)
        text = text.strip("\n").rstrip() if kind == "code" else text.strip()
        if not text:
            return
        section = " ".join(clean(section).split())[:300] if section else None
        self._append(Block(text=text, kind=kind, page=page, section=section or None))

    def accept(self, block: Block) -> None:
        """Take a block the parsing child made with `add`, under the same limits. It is refused, not cleaned again:
        a second pass would trim a section that was cut after a space."""
        self.seconds_left()
        text, section = block.text, block.section
        trimmed = text.strip("\n").rstrip() if block.kind == "code" else text.strip()
        broken = section and (len(section) > 300 or "\n" in section or "\t" in section or clean(section) != section)
        if not text or text != trimmed or clean(text) != text or broken:
            raise IngestError("The file could not be parsed; it may be corrupt or unsupported.")
        self._append(block)

    def _append(self, block: Block) -> None:
        self._left -= len(block.text)
        if self._left < 0 or len(self.blocks) >= MAX_BLOCKS:
            raise IngestError(_TOO_MUCH)
        self.blocks.append(block)

    def paragraphs(self, text: str, kind: str = "text", page: int | None = None, section: str | None = None) -> None:
        for part in re.split(r"\n[ \t]*\n", _NEWLINES.sub("\n", text)):
            self.add(part, kind, page, section)

    def set_meta(self, key: str, value: object) -> None:
        if isinstance(value, str):
            value = " ".join(clean(value).split())[:300]
        if value not in (None, ""):
            self.meta[key] = value

    def table(self, rows, page: int | None = None, section: str | None = None) -> None:
        """First non-empty row is the header. Rows become 'Header: value; ...' under a 'Columns:' line."""
        header: list[str] | None = None
        lines: list[str] = []
        size = 0
        for row in rows:
            self.seconds_left()
            cells = [" ".join(clean("" if c is None else str(c)).split()) for c in row]
            if not any(cells):
                continue
            if header is None:
                header = [c or f"column {i + 1}" for i, c in enumerate(cells)]
                while cells and not cells[-1]:
                    cells.pop()
                    header.pop()
                continue
            header += [f"column {i + 1}" for i in range(len(header), len(cells))]
            lines.append("; ".join(f"{h}: {v}" for h, v in zip(header, cells, strict=False) if v))
            size += len(lines[-1])
            if size > self._left:
                raise IngestError(_TOO_MUCH)
        if header:
            self.add("\n".join(["Columns: " + "; ".join(header), *lines]), "table", page, section)


class Headings:
    """Tracks the heading path."""

    def __init__(self) -> None:
        self._stack: list[tuple[int, str]] = []

    def push(self, level: int, title: str) -> str | None:
        while self._stack and self._stack[-1][0] >= level:
            self._stack.pop()
        self._stack.append((level, " ".join(title.split())[:120]))
        return self.path

    @property
    def path(self) -> str | None:
        return " > ".join(t for _, t in self._stack) or None
