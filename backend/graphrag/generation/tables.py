"""Lists that a document gives as a table, a record list or bullet points: the rows that fit a list question, each with its own line."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from ..models import Chunk
from .evidence import Sources
from .listquery import ListQuery
from .statements import expresses
from .text import akin_to, squash, terms

LONG_CELL = 6  # words; a longer cell is a remark, which mentions other things than the row is about
Cite = tuple[str, str]  # (chunk id, verbatim line)
_RECORD = re.compile(r"^([\w .-]+)\[(\d+)\]\.?([\w .\[\]-]*?): (.*)$")
_KEY = re.compile(r"(?:full |display )?(?:name|title|id|item)", re.I)
# What a column holds, for a question that names another word for it: "Who ..." and a column "Representative".
_COLUMN_KINDS = [
    (re.compile(r"\b(?:name|person|representative|attendee|speaker|contact|employee|engineer|author|lead|head|manager|director|chair|member|owner|inspector|presenter)\b", re.I),
     "PERSON"),
    (re.compile(r"\b(?:organi[sz]ation|company|firm|member|vendor|supplier|customer|client|employer|operator|manufacturer|partner|institution|agency|school|sponsor)\b", re.I),
     "ORGANIZATION"),
    (re.compile(r"\b(?:location|city|town|site|country|place|region|office|venue|branch)\b", re.I), "LOCATION"),
    (re.compile(r"\b(?:product|model|tool|component|system|software|device|application|service)\b", re.I), "PRODUCT"),
    (re.compile(r"\b(?:project|programme|program)\b", re.I), "PROJECT"),
    (re.compile(r"\b(?:event|session|talk|meeting)\b", re.I), "EVENT"),
]  # fmt: skip
# Column names that state a relation in other words than a sentence would.
_COLUMN_RELATIONS = {
    "WORKS_FOR": r"organi[sz]ation|company|employer|firm|affiliation|institution|team|department",
    "HEADQUARTERED_IN": r"head ?office|headquarters|hq|city|town|location|based|country|seat",
    "LOCATED_IN": r"location|city|town|country|place|region|site|venue|office",
    "DEVELOPS": r"maintain\w*|vendor|developer|maker|manufacturer|supplier|built by|producer|creator|author",
    "LEADS": r"lead\w*|head|manager|director|chair\w*|run by|owner",
    "HAS_CEO": r"ceo|chief executive|director|head",
    "SUBSIDIARY_OF": r"parent\w*|owner|owned by|group|operator",
    "ACQUIRED": r"owner|acquired by|buyer|parent",
    "USES": r"uses?|used by|requires?|model|runs on|software|customer|client|user|user of",
    "DEPENDS_ON": r"requires?|depends on|dependenc\w+|needs|uses",
    "FOUNDED": r"founder\w*|founded by",
    "AUTHORED": r"authors?|written by|writer",
    "MEMBER_OF": r"member\w*|group|team|category|organi[sz]ation",
    "PART_OF": r"part of|group|parent|division|department|programme|operator|owner",
    "PARTICIPATED_IN": r"event|session|project|meeting",
}
_LINK = terms("belong belongs have has list register table record entry present attend attended take part taking join named up")
_STANDING = terms("installed deployed placed standing built fitted mounted")
_QUANTITY = re.compile(r"\b(?:units?|quantity|qty|number|count|total|amount|size|capacity|no\.?)\b", re.I)
_YEAR = re.compile(r"\b(?:1[5-9]|20)\d\d\b")


@dataclass
class Row:
    cells: dict[str, str]
    lines: dict[str, Cite]  # column -> where it is written


@dataclass
class Table:
    document_id: str
    title: str
    name: str  # section, sheet or key of the record list
    columns: list[str]
    section: str = ""
    rows: list[Row] = field(default_factory=list)


@dataclass
class Found:
    """One item that a text lists. `quotes`: its own line first."""

    name: str
    quotes: list[Cite]
    note: str = ""


def read_tables(chunks: list[Chunk], titles: dict[str, str], sources: Sources) -> list[Table]:
    """Tables and record lists put together again from the chunks they were cut into."""
    found: dict[tuple, Table] = {}
    for c in sorted(chunks, key=lambda c: (c.document_id, c.ordinal)):
        if c.kind not in ("table", "list"):
            continue
        lines = c.text.split("\n")
        if lines[0].startswith("Columns: "):
            columns = lines[0].removeprefix("Columns: ").split("; ")
            key = (c.document_id, c.section, tuple(columns))
            table = found.setdefault(
                key, Table(c.document_id, titles[c.document_id], (c.section or "").split(" > ")[-1], columns, c.section or "")
            )
            split = re.compile("(?:^|; )(" + "|".join(map(re.escape, sorted(columns, key=len, reverse=True))) + "): ")
            for line in lines[1:]:
                parts = split.split(line)
                cells = dict(zip(parts[1::2], parts[2::2], strict=False))
                if cells and not parts[0] and sources.trusted_quote(c.id, line):
                    table.rows.append(Row(cells, dict.fromkeys(cells, (c.id, line))))
            continue
        for line in lines:
            m = _RECORD.match(line)
            if m is None or not m[3] or not sources.trusted_quote(c.id, line):
                continue
            table = found.setdefault((c.document_id, m[1]), Table(c.document_id, titles[c.document_id], m[1], []))
            while len(table.rows) < int(m[2]) and len(table.rows) < 500:
                table.rows.append(Row({}, {}))
            if int(m[2]) > len(table.rows) or int(m[2]) < 1:
                continue
            row, column = table.rows[int(m[2]) - 1], re.sub(r"\[\d+\]", "", m[3])
            row.cells[column] = f"{row.cells[column]}; {m[4]}" if column in row.cells else m[4]
            row.lines.setdefault(column, (c.id, line))
            if column not in table.columns:
                table.columns.append(column)
    for t in found.values():
        t.rows = [r for r in t.rows if r.cells]
    return [t for t in found.values() if t.rows]


class TableReader:
    """One list question against one table. Every word of the question has to be accounted for, by the table or by its rows."""

    def __init__(self, query: ListQuery, table: Table, chunks: list[Chunk], kind_of: dict[str, set[str]]):
        self.q, self.t, self.kind_of = query, table, kind_of
        self.label = terms(f"{table.title} {table.section} {table.name}".replace("_", " "))
        self.subject = terms(table.name.replace("_", " "))
        self.headers = terms(" ".join(table.columns).replace("_", " "))
        # What the file says about itself: its beginning, its notes, and the text over the table. A name that only comes up
        # somewhere else in the document does not say what the table is about.
        own = {line for row in table.rows for _, line in row.lines.values()}
        ids = {c for row in table.rows for c, _ in row.lines.values()}
        start = min((c.ordinal for c in chunks if c.id in ids), default=0)
        about = [
            c for c in chunks
            if c.ordinal == 0 or c.kind in ("table", "list") or c.ordinal < start and c.section == table.section
        ]  # fmt: skip
        text = " ".join([table.title, table.section, *(s for c in about for s in c.text.split("\n") if s not in own)]).replace(
            "_", " "
        )
        self.around, self.around_flat = terms(text), squash(text)
        self.strength = 0  # 3: the table is named after the items, 2: a column is, 1: a column holds things of that kind

    def find(self) -> list[Found] | None:
        """The fitting rows, an empty list when the table is the right one and no row fits, or None when it is another table."""
        column = self._item_column()
        if column is None:
            return None
        rows = self._fitting(column)
        if rows is None:
            return None
        out: dict[str, Found] = {}
        for row, shown in rows:
            value = row.cells.get(column, "").strip()
            if not value or len(value.split()) > 12:
                continue
            quotes = list(dict.fromkeys([row.lines[column], *(row.lines[c] for c in shown)]))
            note = "; ".join(f"{c}: {row.cells[c]}" for c in shown if len(row.cells[c].split()) <= LONG_CELL)
            out.setdefault(squash(value), Found(value, quotes, note))
        return list(out.values())

    def amounts(self) -> list[tuple[str, str, list[Cite]]] | None:
        """ "How many turbines are at X?" in a table of sites with a column of units: (site, number, lines)."""
        if not self.q.names or not (akin_to(self.q.head, self.label) or akin_to(self.q.head, self.headers)):
            return None
        numbers = [
            c
            for c in self.t.columns
            if sum(bool(re.fullmatch(r"[\d,. ]+", r.cells.get(c, "x"))) for r in self.t.rows) > len(self.t.rows) / 2
        ]
        column = next((c for c in numbers if akin_to(self.q.head, terms(c))), None) or next(
            (c for c in numbers if _QUANTITY.search(c)), None
        )
        if column is None or akin_to(self.q.head, terms(self.t.columns[0])):
            return None
        # "installed at X" only says that they are there.
        asked = frozenset(w for w in self.q.asked if not akin_to(w, _STANDING))
        words = frozenset(w for w in self.q.words if not akin_to(w, _STANDING))
        self.q = replace(self.q, words=words, asked=asked)
        rows = self._fitting(None)
        if not rows:
            return None
        key = self.t.columns[0]
        return [(r.cells.get(key, ""), r.cells[column], [r.lines[column]]) for r, _ in rows if r.cells.get(column)]

    # ---------- which column holds the items ----------
    def _item_column(self) -> str | None:
        columns, head = self.t.columns, self.q.head
        if head:
            named = [c for c in columns if akin_to(head, terms(c.replace("_", " ")))]
            if named:
                self.strength = 2
                return min(named, key=lambda c: (len(c.split()), columns.index(c)))
        key = next((c for c in columns if _KEY.fullmatch(c)), columns[0])
        if head and akin_to(head, self.subject):
            self.strength = 3
            return key
        self.strength = 1
        if self.q.kinds:
            fits = [c for c in columns if self._kind_fits(c)]
            return key if key in fits else fits[0] if fits else None
        return None

    def _kind_fits(self, column: str) -> bool:
        kinds = self.q.kinds or frozenset()
        values = [v for r in self.t.rows if (v := r.cells.get(column))]
        known = [k for v in values if (k := self.kind_of.get(squash(v)))]
        says = next((kind for pattern, kind in _COLUMN_KINDS if pattern.search(column.replace("_", " "))), None)
        if says and not _KEY.fullmatch(column):
            return says in kinds
        return bool(known) and sum(bool(k & kinds) for k in known) >= 0.5 * len(values)

    # ---------- which rows fit ----------
    def _fitting(self, item: str | None) -> list[tuple[Row, list[str]]] | None:
        rows: list[tuple[Row, list[str]]] = [(r, []) for r in self.t.rows]
        scoped = 0  # parts of the question that say which table is meant
        others = [c for c in self.t.columns if c != item]
        filtered: list[str] = []
        for forms in self.q.names:
            flat = [squash(f.replace("_", " ")) for f in forms]
            column = self._column_with(lambda v, flat=flat: any(f in squash(v) for f in flat), others)
            if column and not any(f.strip() and f in squash(f"{self.t.title} {self.t.name}".replace("_", " ")) for f in flat):
                whole = [(r, s) for r, s in rows if squash(r.cells.get(column, "")) in flat]
                rows = (
                    [(r, [*s, column]) for r, s in rows if any(f in squash(r.cells.get(column, "")) for f in flat)]
                    if not whole
                    else [(r, [*s, column]) for r, s in whole]
                )
                filtered.append(column)
            elif any(f in self.around_flat for f in flat):
                scoped += 1
            else:
                return None
        for word in sorted(self.q.words | self.q.years):
            if akin_to(word, self.label) or self._phrase_of_context(word):
                scoped += 1
                continue
            column = self._column_with(lambda v, word=word: akin_to(word, terms(v)), others, short=True)
            if column is None and akin_to(word, self.headers):
                continue
            column = column or self._column_with(lambda v, word=word: akin_to(word, terms(v)), others)
            if column:
                rows = [(r, [*s, column]) for r, s in rows if akin_to(word, terms(r.cells.get(column, "")))]
                filtered.append(column)
            elif akin_to(word, self.around):
                scoped += 1
            else:
                return None
        if self.q.period:
            dated = self._in_period(rows)
            if dated is not None:
                rows = dated
                filtered.append("")
            elif self.q.period[0] != self.q.period[1] or not akin_to(self.q.period[0], self.around):
                return None
        if not self._relations_shown(filtered, scoped) or not (scoped or filtered):
            return None
        return [(r, list(dict.fromkeys(s))) for r, s in rows]

    def _phrase_of_context(self, word: str) -> bool:
        """ "control room manifest": words that stand side by side in the question and in the description of the file."""
        return any(word in terms(pair) and squash(pair) in self.around_flat for pair in self.q.pairs)

    def _column_with(self, holds, columns: Iterable[str], short: bool = False) -> str | None:
        """The column with the value, and a short cell before a remark that happens to mention it."""
        hits = {c: n for c in columns if (n := sum(bool(v) and holds(v) for r in self.t.rows if (v := r.cells.get(c, ""))))}
        sizes = {c: max(len(r.cells.get(c, "").split()) for r in self.t.rows) for c in hits}
        asked = [c for c in hits if self._says_relation(c)]
        brief = [c for c in hits if sizes[c] <= LONG_CELL]
        if asked or brief or short:
            return (asked or brief or [None])[0]
        return min(hits, key=lambda c: sizes[c]) if hits else None

    def _says_relation(self, column: str) -> bool:
        name = column.replace("_", " ")
        if any(akin_to(w, terms(name)) for w in self.q.asked):
            return True
        return any(
            expresses(name, r) or bool(re.search(rf"\b(?:{_COLUMN_RELATIONS.get(r, '(?!)')})\b", name, re.I))
            for c in self.q.conditions for r in c.ask.ends
        )  # fmt: skip

    def _relations_shown(self, filtered: list[str], scoped: int) -> bool:
        """The relation the question asks for is the one that the table or the column of the condition stands for."""
        asked = {w for w in self.q.asked if not akin_to(w, _LINK)}
        if not asked or any(c and self._says_relation(c) for c in filtered):
            return True
        return all(akin_to(w, self.label | self.headers) for w in asked) or bool(
            filtered
            and all(akin_to(w, terms(" ".join(r.cells.get(c, "") for r in self.t.rows for c in filtered if c))) for w in asked)
        )

    def _in_period(self, rows: list[tuple[Row, list[str]]]) -> list[tuple[Row, list[str]]] | None:
        first, last = self.q.period or ("", "")
        dated = [c for c in self.t.columns if sum(bool(re.match(r"\W*(?:\d{1,2} \w+ |\w+ )?(?:1[5-9]|20)\d\d\b", r.cells.get(c, ""))) for r in self.t.rows) * 2 > len(self.t.rows)
                 or sum(bool(re.fullmatch(r"(?:1[5-9]|20)\d\d(?:-\d\d){0,2}", r.cells.get(c, ""))) for r in self.t.rows) * 2 > len(self.t.rows)]  # fmt: skip
        meant = [c for c in dated if any(akin_to(w, terms(c)) for w in self.q.asked | self.q.words)]
        # "the January 2024 register" is dated as a whole, and its rows have other dates.
        whole = first == last and akin_to(first, self.around)
        column = (meant or (dated if len(dated) == 1 and not whole else [None]))[0]
        if column is None:
            return None
        return [(r, [*s, column]) for r, s in rows if (y := _YEAR.search(r.cells.get(column, ""))) and first <= y.group() <= last]
