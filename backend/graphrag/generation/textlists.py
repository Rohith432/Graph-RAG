"""Lists that a document states in running text: bullet points under a lead-in or a heading, and "A, B and C" in one sentence."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..models import Chunk, Entity
from .asks import doer_ends
from .chain import PEOPLE, kinds_of
from .evidence import Sources
from .listquery import ListQuery
from .statements import expresses
from .tables import Cite, Found
from .text import akin_to, name_form, sentences, squash, stem, terms

_BULLET = re.compile(r"\s*(?:[-*•–]|\d{1,2}[.)])\s+")
_WORDS = dict(zip("two three four five six seven eight nine ten eleven twelve".split(), range(2, 13), strict=True))
_PART = r"[A-Z][\w&'’.-]*"
_RUN = re.compile(
    rf"(?:[Tt]he\s+)?((?-i:{_PART}(?:\s+(?:(?:of|de|van|von|for)\s+(?:the\s+)?)?(?:{_PART}|\d[\w.-]*))*))(?:\s*\([^)]*\))?"
)
_SEPARATOR = re.compile(r"\s*(?:,\s*(?:and|or|as well as)?|;|\band\b|\bas well as\b|&)\s*(?:also\s+)?")
_DENIED = re.compile(
    r"\b(?:not|never|no longer|neither|nor|denied|declined|refused|withdr[ae]w|apolog\w+|absent|instead of|rather than|former(?:ly)?)\b|n['’]t\b",
    re.I,
)
_UNSURE = re.compile(r"\b(?:rumou?r\w*|in talks|might|may|could|plans? to|planned|proposed|considering|speculat\w+|if)\b", re.I)
_ON_STAGE = re.compile(r"\b(?:speakers?|panel+ists?|presenters?|participants?|attendees|guests?)$", re.I)


@dataclass
class TextList:
    items: list[Found]
    stated: int | None = None  # "Three groups ...": how many the text says there are


@dataclass
class _Line:
    chunk: Chunk
    text: str
    bullet: bool


@dataclass
class _Bullets:
    lead: _Line | None
    path: str
    lines: list[_Line] = field(default_factory=list)


class TextReader:
    def __init__(self, query: ListQuery, title: str, chunks: list[Chunk], sources: Sources, names: NameFinder):
        first = next((c.text.split("\n")[0] for c in chunks if c.ordinal == 0), "")
        self.title = f"{title} {first if len(first.split()) <= 15 else ''}".replace("_", " ")
        self.q, self.sources, self.names = query, sources, names
        self.lines = self._read(chunks)
        self.around = f"{self.title} " + " ".join(x.text for x in self.lines)
        self.context = terms(self.around)

    def _read(self, chunks: list[Chunk]) -> list[_Line]:
        out: list[_Line] = []
        said: set[str] = set()
        for c in sorted(chunks, key=lambda c: c.ordinal):
            if c.kind in ("table", "code"):
                continue
            for raw in c.text.split("\n"):
                line = raw.strip()
                if line and line not in said:  # the end of one chunk is repeated at the start of the next
                    said.add(line)
                    out.append(_Line(c, line, bool(_BULLET.match(line))))
        return out

    def find(self) -> list[TextList]:
        sentences_ = self._in_sentences()
        # Who chairs a panel or introduces it is named near it too, so a sentence that lists the speakers is the better source.
        found = [*self._bullet_lists(), *sentences_, *self._under_heading(), *([] if sentences_ else self._on_stage())]
        return [x for x in found if x.items]

    # ---------- does this place speak about what is asked ----------
    def _about(self, near: str, wide: str, *, head: bool = True) -> bool:
        """Names and words of the question are near the list or in the heading and title above it; the kind of item is near it."""
        flat, said, context = squash(f"{near} {wide}"), terms(f"{near} {wide}"), self.context
        if head and not self._named(terms(near)):
            return False
        if any(not any(squash(f) in flat for f in forms) for forms in self.q.names):
            return False
        return all(akin_to(w, said) or w in self._modifiers and akin_to(w, context) for w in self.q.words) and all(
            y in flat for y in self.q.years
        )

    @staticmethod
    def _short_in(name: str, flat: str) -> bool:
        """ "the Trust" in a document that names one in full."""
        return len(name.split()) > 1 and f" the {squash(name).split()[-1]} " in flat

    def _named(self, words: set[str]) -> bool:
        """The kind of item, or the role it was asked for in: "Which firms are customers of X?"."""
        return any(akin_to(w, words) for w in [self.q.head, *self.q.asked] if w)

    @property
    def _modifiers(self) -> set[str]:
        return terms(self.q.noun)

    def _relation_said(self, text: str) -> bool:
        ends = [r for c in self.q.conditions for r in c.ask.ends]
        if not self.q.asked and self.q.head:
            return True
        return any(expresses(text, r) for r in ends) or any(akin_to(w, terms(text)) for w in self.q.asked)

    def _path(self, c: Chunk) -> str:
        return f"{self.title} {(c.section or '').replace(' > ', ' ')}"

    # ---------- bullet points ----------
    def _bullet_lists(self) -> list[TextList]:
        runs: list[_Bullets] = []
        before: _Line | None = None
        for line in self.lines:
            if not line.bullet:
                before = line
                continue
            last = runs[-1].lines[-1] if runs else None
            if last is not None and last.chunk.section == line.chunk.section and before is runs[-1].lead:
                runs[-1].lines.append(line)
            else:
                runs.append(_Bullets(before, self._path(line.chunk), [line]))
        return [found for run in runs if (found := self._bullets(run))]

    def _bullets(self, run: _Bullets) -> TextList | None:
        heading = (run.lines[0].chunk.section or "").split(" > ")[-1]
        lead = run.lead if run.lead and run.lead.chunk.section == run.lines[0].chunk.section else None
        last = sentences(lead.text)[-1] if lead else ""
        intro = last if last.endswith(":") else ""
        if not self._about(f"{heading} {intro}", run.path):
            return None
        if _DENIED.search(intro) or not intro and not self._named(terms(heading)):
            return None
        said = f"{heading} {intro} {run.path}"
        if not self._relation_said(said) and not akin_to(self.q.head, terms(said)):
            return None
        items = []
        for line in run.lines:
            if not self.sources.trusted_quote(line.chunk.id, line.text):
                continue
            quotes: list[Cite] = [(line.chunk.id, line.text)]
            if intro and lead and self.sources.trusted_quote(lead.chunk.id, last):
                quotes.append((lead.chunk.id, last))
            if name := self.names.of_bullet(_BULLET.sub("", line.text, count=1), self.q.kinds):
                items.append(Found(name, quotes))
        return TextList(items, self._number(intro))

    def _number(self, text: str) -> int | None:
        head = re.escape(stem(self.q.head)[:5]) if self.q.head else None
        m = re.search(rf"\b(\d{{1,2}}|{'|'.join(_WORDS)})\s+(?:[\w-]+\s+){{0,3}}{head}", text, re.I) if head else None
        return None if m is None else int(m[1]) if m[1].isdigit() else _WORDS[m[1].lower()]

    # ---------- one sentence ----------
    def _in_sentences(self) -> list[TextList]:
        out = []
        for line in self.lines:
            for s in sentences(line.text):
                if not self.sources.trusted_quote(line.chunk.id, s) or _DENIED.search(s) or _UNSURE.search(s):
                    continue
                stated = self._number(s)
                names = self._after_noun(s, stated)
                # "Panel: Old Theatres. ... The speakers are A and B." names the panel once, before.
                before = line.text[: line.text.find(s)] if _ON_STAGE.search(self.q.noun) else ""
                if names and self._about(s, f"{self._path(line.chunk)} {before}"):
                    names = names[:stated] if stated else names
                elif not (names := self._joined(s, self._path(line.chunk))):
                    continue
                out.append(TextList([Found(n, [(line.chunk.id, s)]) for n in names], stated))
        return out

    def _after_noun(self, s: str, stated: int | None) -> list[str]:
        """ "Two subsidiaries: A, bought in May, and B", "its customers include A and B"."""
        for m in re.finditer(
            r"\b([\w-]+)(?::|,? (?:are|were|include|includes|included|including|such as|namely|like)\b:?)\s+", s
        ):
            if self._named({stem(m[1])}):
                names = self.names.run(s[m.end() :], self.q, stated)
                if names:
                    return names
        return []

    def _joined(self, s: str, path: str) -> list[str]:
        """ "A, B and C joined X": two or more names side by side, at the right end of the verb."""
        if not self.q.conditions or len(self.q.conditions) > 1 or self.q.conditions[0].inner or not self.q.names:
            return []
        ask = self.q.conditions[0].ask
        flat = squash(s)
        whole = squash(f"{self.around} {path}")
        if not all(
            any(squash(f) in flat or self._short_in(f, flat) and squash(f) in whole for f in forms) for forms in self.q.names
        ) or not self._about(s, path, head=False):
            return []
        for m in _RUN.finditer(s):
            names = self.names.run(s[m.start() :], self.q)
            if len(names) < 2:
                continue
            stop = s.find(names[-1], m.start()) + len(names[-1])
            if doer_ends(s, (m.start(), stop), ask.ends, ask.words):
                return names
        return []

    # ---------- a heading that names the kind of item ----------
    def _under_heading(self) -> list[TextList]:
        """ "Customers", and below it "Alder uses it for planning, and Birch runs it at night." Only the first sentence is about
        all of them; what follows tells more about one."""
        out, seen = [], set()
        for line in self.lines:
            section = line.chunk.section or ""
            heading = section.split(" > ")[-1]
            if line.bullet or section in seen or line.text == heading or not self.q.kinds:
                continue
            seen.add(section)
            if len(terms(heading)) > 2 or not self._about(heading, self._path(line.chunk)):
                continue
            s = sentences(line.text)[0]
            if _DENIED.search(s) or not self.sources.trusted_quote(line.chunk.id, s):
                continue
            out.append(TextList([Found(n, [(line.chunk.id, s)]) for n in self.names.inside(s, self.q)]))
        return out

    # ---------- who was on a panel ----------
    def _on_stage(self) -> list[TextList]:
        if self.q.kinds != PEOPLE or not _ON_STAGE.search(self.q.noun):
            return []
        out = []
        for line in self.lines:
            flat = squash(line.text)
            said = sum(any(squash(f) in flat for f in forms) for forms in self.q.names)
            if not said and not any(akin_to(w, terms(line.text)) for w in self.q.words):
                continue
            if not self._about(line.text, self._path(line.chunk), head=False):
                continue
            items = [
                Found(n, [(line.chunk.id, s)])
                for s in sentences(line.text)
                if not _DENIED.search(s) and self.sources.trusted_quote(line.chunk.id, s)
                for n in self.names.inside(s, self.q)
            ]
            out.append(TextList(items))
        return out


class NameFinder:
    """Names in a text, with the known entities deciding where a name ends and what kind of thing it is."""

    def __init__(self, entities: dict[str, Entity], named_in):
        self.named_in = named_in
        self.kind_of: dict[str, set[str]] = {}
        self._main: dict[str, tuple[int, str]] = {}  # name -> the type that most of its mentions have
        for e in entities.values():
            for name in (e.name, *e.aliases):
                form = name_form(name)
                count, _ = self._main.get(form, (0, ""))
                if e.mention_count > count:
                    self._main[form] = (e.mention_count, e.type)
                self.kind_of.setdefault(form, set()).add(e.type)

    def fits(self, name: str, kinds: frozenset[str] | None) -> bool | None:
        """None when the name is not known."""
        known = self.kind_of.get(squash(name))
        return None if known is None else not kinds or bool(known & kinds)

    def inside(self, s: str, q: ListQuery) -> list[str]:
        """Known entities of the wanted kind, in the order of the sentence."""
        asked = {squash(f) for forms in q.names for f in forms}
        found: dict[str, int] = {}
        flat = squash(s)
        for e in self.named_in(s):
            form = next((f for f in (e.name, *e.aliases) if squash(f) in flat), e.name)
            if (
                q.kinds
                and self._main.get(squash(form), (0, e.type))[1] in q.kinds
                and squash(form) not in asked
                and not any(squash(form) in squash(k) for k in found)
            ):
                found[form] = flat.find(squash(form))
        return sorted(found, key=lambda n: found[n])

    def run(self, text: str, q: ListQuery, stated: int | None = None) -> list[str]:
        """The names at the start of a text that are joined by commas and "and"; remarks between commas are passed over. When the
        text says how many there are, "a studio in Mill Lane" can be one of them."""
        plain: set[str] = set()
        asked = {squash(f) for forms in q.names for f in forms}
        names: list[str] = []
        at = 0
        while True:
            m = _RUN.match(text, at)
            if m:
                name = self._cut(m.group(1))
                if squash(name) in asked:
                    break
                names.append(name)
                at = m.start(1) + len(name)
                tail = re.match(r"\s*\([^)]*\)", text[at:])
                at += tail.end() if tail else 0
            elif names and stated and len(names) < stated and (thing := re.match(r"(?:an?|the)\s+([a-z][^,;.]*)", text[at:])):
                names.append(thing[1])
                plain.add(thing[1])
                at += thing.end()
            elif names and (remark := re.match(r"[a-z][^,;.]*(?=,)", text[at:])):
                at += remark.end()
            else:
                break
            gap = _SEPARATOR.match(text, at)
            if gap is None:
                break
            at = gap.end()
        # "the President and Director-General": titles are no names.
        names = [n for n in names if n in plain or squash(n) in self.kind_of or not (kinds_of(n) == PEOPLE or len(n) == 1)]
        known = [self.fits(n, q.kinds) for n in names]
        if not any(known) and (q.kinds or not names):
            return []
        return [n for n, k in zip(names, known, strict=True) if k is not False]

    def _cut(self, name: str) -> str:
        """Slides and tables lose their line ends: "Alder Retail Alder Marine is ..." begins a new line where a word comes again."""
        name = re.sub(r"[.'’]+$", "", name)
        if squash(name) in self.kind_of:
            return name
        words = name.split()
        for n in range(len(words) - 1, 0, -1):
            if squash(" ".join(words[:n])) in self.kind_of and (words[n] in words[:n]):
                return " ".join(words[:n])
        again = next((n for n in range(1, len(words)) if words[n] in words[:n]), None)
        return " ".join(words[:again])

    def of_bullet(self, text: str, kinds: frozenset[str] | None) -> str | None:
        """What a bullet point is about: its bold words, the name it begins with, or all of it when it is short."""
        plain = re.sub(r"[*_`]{1,2}", "", text)
        bold = re.match(r"(?:(?:A|An|The)\s+)?[*_]{2}([^*_]+)[*_]{2}", text)
        m = _RUN.match(plain)
        name = bold[1] if bold else self._cut(m[1]) if m else ""
        if (
            not bold
            and not kinds
            and re.match(rf"(?:The )?{re.escape(name)} [a-z]", plain)
            and len(name.split()) == 1
            and not self.fits(name, None)
        ):
            name = ""  # "Close the shop at noon" begins with a capital and no name
        if name and self.fits(name, kinds) is not False and (len(name.split()) > 1 or self.fits(name, kinds) or kinds is None):
            return name
        if kinds:
            first = [e for e in self.named_in(re.split(r"[,;:.]", plain)[0]) if e.type in kinds]
            if first:
                return first[0].name
        short = re.split(r"(?<=\w)[.;:](?:\s|$)| [–-] ", plain)[0]
        return short if (name or not kinds) and len(short.split()) <= 15 else None
