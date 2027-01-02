"""Facts stated by layout instead of grammar: table rows, 'key: value' records from JSON or YAML, and affiliation lines."""

from __future__ import annotations

import re
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass

from .. import ontology
from ..models import RawRelation
from . import patterns as P

# "components[2].vendor: Acme" -> record "components[2]", key "vendor". The first index marks the record.
KEY_PATH = re.compile(r"(?m)^(?P<record>[\w-]+(?:\.[\w-]+)*\[\d+\])\.(?P<key>[\w-]+)(?:\[\d+\])?:[ \t]+(?P<value>\S.*)$")
PROSE = re.compile(r"\S+(?:\s+\S+){4,}[.!?]$")
_CONFIDENCE = 0.7
_UNREAL = re.compile(
    r"(?:is |was |still )?(?:planned|proposed|cancell?ed|pending|rejected|withdrawn|tentative|rumou?red|draft|idea|under (?:consideration|discussion)|"
    r"not (?:started|signed|approved|confirmed)|unconfirmed|prospective|in negotiation)\b",
    re.IGNORECASE,
)
_STATUS = frozenset({"status", "state", "stage", "phase", "decision"})
_JOB = re.compile(r"(?P<job>[A-Za-z][A-Za-z -]{1,50}?)(?:,| of(?: the)?| for(?: the)?| at(?: the)?)\s+$")

Entity = tuple[str, str]  # name, type
InCell = Callable[[int, int], list[tuple[Entity, int, int]]]


@dataclass(frozen=True)
class Record:
    cells: tuple[tuple[str, int, int], ...]  # header, value start, value end
    start: int
    end: int


def prose_cells(text: str) -> Iterator[tuple[int, int]]:
    """Values of key paths that are whole sentences: the grammar rules read those."""
    for m in KEY_PATH.finditer(text):
        if PROSE.search(m["value"]):
            yield m.span("value")


def find_records(text: str) -> tuple[list[Record], list[tuple[int, int]]]:
    """Records, and the character spans that are layout and not sentences."""
    records, layout, pos = [], [], 0
    for line in text.split("\n"):
        pieces = P.CELL_SPLIT.split(line)
        if line.startswith("Columns:"):
            layout.append((pos, pos + len(line)))
        elif len(pieces) > 1 and sum(bool(P.CELL.fullmatch(p)) for p in pieces) > 1:
            layout.append((pos, pos + len(line)))
            cells: list[tuple[str, int, int]] = []
            at = pos
            for piece in pieces:
                if m := P.CELL.fullmatch(piece):
                    cells.append((m[1].lower(), at + m.start(2), at + m.end(2)))
                elif cells:  # a value that itself contains a separator
                    cells[-1] = (*cells[-1][:2], at + len(piece.rstrip()))
                at += len(piece) + 1
            if cells:
                records.append(Record(tuple(cells), pos + len(line) - len(line.lstrip()), pos + len(line.rstrip())))
        pos += len(line) + 1
    groups: dict[str, list[tuple[str, int, int]]] = {}
    for m in KEY_PATH.finditer(text):
        groups.setdefault(m["record"], []).append((m["key"].lower().replace("_", " ").replace("-", " "), *m.span("value")))
        prose = PROSE.search(m["value"])
        layout.append((m.start(), m.start("value") if prose else m.end()))
    records += [Record(tuple(cells), text.rfind("\n", 0, cells[0][1]) + 1, cells[-1][2]) for cells in groups.values()]
    return records, sorted(layout)


def _subject(cells: Sequence[tuple[str, int, int]], alone: list[list[Entity]]) -> int | None:
    """The cell that names what the record is about."""
    single = [i for i, found in enumerate(alone) if len(found) == 1]
    named = [i for i in single if cells[i][0] in P.SUBJECT_HEADERS]
    if 0 in named or not named:
        return 0 if 0 in single and (0 in named or cells[0][0] not in P.HEADERS) else None
    return named[0]


def record_relations(text: str, record: Record, entities_in: InCell, about: Entity | None) -> Iterator[RawRelation]:
    """`about` is the subject of the document: a table of two columns such as "Fact; Value" speaks of it."""
    cells = record.cells
    if about and len(cells) == 2 and cells[0][0] in P.FACT_HEADERS:
        yield from _fact(text, record, entities_in, about)
        return
    if any(h in _STATUS and _UNREAL.match(text[a:z]) for h, a, z in cells):
        return
    inside = [entities_in(a, z) for _, a, z in cells]
    alone = [_only_names(text, a, z, found) for (_, a, z), found in zip(cells, inside, strict=True)]
    s = _subject(cells, alone)
    if s is None:
        return
    subject = alone[s][0]
    job = next(((text[a:z], a) for i, (h, a, z) in enumerate(cells) if i != s and h in P.ROLE_HEADERS and z - a <= 60), None)
    title = re.split(r",|;| and ", job[0])[0].strip() if job else None

    def made(source: Entity, relation: str, target: Entity | None, header: str, cell_end: int, **more: str | None) -> RawRelation:
        end = max(cell_end, cells[s][2]) if "\n" in text[record.start : record.end] else record.end
        return RawRelation(source=source[0], source_type=source[1], relation=relation, target=target and target[0],
                           target_type=target and target[1], raw_predicate=header, quote=text[record.start : end],
                           start=record.start, end=end, confidence=_CONFIDENCE, **more)  # fmt: skip

    for i, (header, a, z) in enumerate(cells):
        if i == s:
            continue
        for relation, forward in P.HEADERS.get(header, ()):
            if ontology.RELATIONS[relation].literal:
                date = P.iso_date(text[a:z])
                if date and ontology.signature_ok(relation, subject[1], None):
                    yield made(subject, relation, None, header, z, literal=date)
                continue
            fitting = False
            for other in alone[i]:
                (x, y), name = ((subject, other) if forward else (other, subject)), relation
                if relation == "WORKS_FOR" and title and re.fullmatch(r"(?i)ceo|chief executive(?: officer)?", title):
                    x, y, name = other, subject, "HAS_CEO"
                elif relation == "WORKS_FOR" and title and P.HEAD_OF_ORGANIZATION.fullmatch(title):
                    name = "LEADS"
                if x[0] != y[0] and ontology.signature_ok(name, x[1], y[1]):
                    fitting = True
                    yield made(x, name, y, header, z, role=title if name in ("WORKS_FOR", "LEADS") else None)
            if fitting:
                break
    if job and subject[1] == "PERSON":  # "Lead maintainer, Atlas"
        for entity, a, _ in entities_in(job[1], job[1] + len(job[0])):
            m = _JOB.match(text[job[1] : a])
            words = m["job"].lower().split() if m else []
            noun = next((w for w in (words[-1:] + words[:1]) if w in P.NOUNS), None)
            for relation, holder_first in P.NOUNS.get("lead" if "lead" in words else noun or "", ()):
                x, y = (subject, entity) if holder_first else (entity, subject)
                if ontology.signature_ok(relation, x[1], y[1]):
                    yield made(x, relation, y, " ".join(words), job[1] + len(job[0]), role=m["job"] if m else None)
                    break


def _fact(text: str, record: Record, entities_in: InCell, about: Entity) -> Iterator[RawRelation]:
    (_, a, z), (_, start, end) = record.cells
    header = text[a:z].lower()
    common = {
        "raw_predicate": header,
        "quote": text[record.start : record.end],
        "start": record.start,
        "end": record.end,
        "confidence": _CONFIDENCE,
    }
    for relation, forward in P.HEADERS.get(header, ()):
        if ontology.RELATIONS[relation].literal:
            date = P.iso_date(text[start:end])
            if date and ontology.signature_ok(relation, about[1], None):
                yield RawRelation(
                    source=about[0], source_type=about[1], relation=relation, literal=date, title_endpoint="source", **common
                )
            continue
        fitting = [e for e in _only_names(text, start, end, entities_in(start, end)) if e[0] != about[0]]
        for x, y in [(about, e) if forward else (e, about) for e in fitting]:
            if ontology.signature_ok(relation, x[1], y[1]):
                yield RawRelation(source=x[0], source_type=x[1], relation=relation, target=y[0], target_type=y[1],
                                  title_endpoint="source" if forward else "target", **common)  # fmt: skip
        if fitting:
            return


def _only_names(text: str, a: int, z: int, found: list[tuple[Entity, int, int]]) -> list[Entity]:
    """Entities of a cell, only if the cell is nothing but a list of entities."""
    rest, pos = [], a
    for _, s, e in found:
        rest.append(text[pos:s])
        pos = e
    rest.append(text[pos:z])
    return [entity for entity, _, _ in found] if all(P.LIST_GLUE.fullmatch(r) for r in rest) else []


_HEADING = re.compile(
    r"(?m)^(?:#+ )?(?:(?:our|the|main|current|key|core) )*(?P<word>[A-Za-z][A-Za-z -]{2,30}?)(?P<colon>:)?[ \t]*(?P<rest>(?<=:)[^\n]+)?$",
    re.I,
)
_BULLET = re.compile(r"[ \t]*(?:[-*•]|\d+[.)])[ \t]+")
_GLUE = re.compile(r"(?:\s|,|;|/|&|\band\b|\bthe\b|\([a-z ]{2,20}\))*", re.I)


def headed_lists(text: str, known: dict[str, list[tuple[str, bool]]]) -> Iterator[tuple[str, list[tuple[int, int]]]]:
    """(header word, spans of the list items or of the one line that follows) for headings that name a relation."""
    for m in _HEADING.finditer(text):
        word = m["word"].lower()
        if word not in known or any(pair[0] in ("WORKS_FOR", "LOCATED_IN", "HEADQUARTERED_IN") for pair in known[word]):
            continue
        if m["rest"]:
            yield word, [m.span("rest")]
            continue
        items, at = [], m.end()
        while gap := re.match(r"\s*", text[at:]):
            start = at + gap.end()
            end = text.find("\n", start)
            end = len(text) if end < 0 else end
            bullet = _BULLET.match(text, start)
            if start >= end or not bullet and items:
                break
            items.append((bullet.end() if bullet else start, end))
            at = end
            if not bullet:
                sentence = re.search(r"[.!?](?=\s|$)", text[start:end])
                items = [(start, start + sentence.start() if sentence else end)]
                break
        yield word, items


def leading_name(text: str, a: int, z: int, s: int, e: int, names: list[tuple[int, int]]) -> bool:
    """Whether the name at s:e is what the item names: the item begins with it, or is nothing but a list of names."""
    if re.fullmatch(r"(?:(?:an?|the|one|running|recent|working)\s+)*", text[a:s], re.I):
        bulleted = _BULLET.search(text[max(0, a - 4) : a]) is not None
        if bulleted:
            return True
    pos = a
    for start, end in names:
        if not _GLUE.fullmatch(text[pos:start]):
            return False
        pos = end
    return _GLUE.fullmatch(text[pos:z].rstrip(". ")) is not None
