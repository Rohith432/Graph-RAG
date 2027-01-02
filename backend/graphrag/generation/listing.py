"""Answers to "which ..." and "how many ..." from the whole visible graph and from the lists that the documents give, because the
best few passages cannot be counted. The question is first turned into an explicit query (see listquery)."""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from ..interfaces import GraphStore
from ..models import Answer, Assertion, Chunk, Entity, Evidence, Principal
from ..ontology import RELATIONS
from .asks import Ask
from .chain import ORGS, PEOPLE, PLACES, THINGS, Walker, wants_list
from .draft import Draft
from .evidence import gives_orders
from .listquery import PLACED, VERBAL, Condition, ListQuery, may_list, over_time, read_list_query
from .tables import Cite, Found, Table, TableReader, read_tables
from .text import NUMBER_PHRASE, akin_to, name_form, read_question, sentences, squash, terms
from .textlists import NameFinder, TextReader

MAX_ITEMS = 25
MAX_STATED = 2
MAX_PLACES = 30
PARTIAL = "Counted from what was found in the documents, which may not be everything."
OPEN = "Collected from several statements in the documents, so the list may be incomplete."

# "X sells Y" and the like are kept as OTHER; they count when products of X are asked for. "supplied by" turns the ends round.
_OFFERED = re.compile(
    r"\b(?:sells?|sold|selling|offers?|offered|markets|marketed|supplie[sd]|supplier of|ships?|shipped|launch(?:es|ed)|releas(?:es|ed)|introduc(?:es|ed)"
    r"|unveil(?:s|ed)|makes?|made|maker of|manufactur\w+|produc(?:es|ed|er of)|designs|designed|develops?|developed|builds?|built|delivers?|delivered)\b",
    re.I,
)
_ADJECTIVE = re.compile(r"-(?:based|derived|like|led|owned|related|style|type|specific)$", re.I)  # "Kelp-based" is no thing
_TURNED = re.compile(r"\b(?:by|from)$", re.I)


def list_answer(graph: GraphStore, principal: Principal, draft: Draft, *, asked: bool, may_abstain: bool) -> Answer | None:
    """The best passages need not be about the question, so their strength is not checked. None leaves it to the usual ways.
    `asked`: the question was recognised as one for a list; otherwise only its wording is known, and one item is no list."""
    question = read_question(draft.result.question, draft.result.entities)
    if not (asked or wants_list(question.text) or over_time(question.text) or may_list(question.text)):
        return None
    walker = Walker(graph, principal, draft.result, draft.sources, question)
    query = read_list_query(question, walker.spans)
    if query is None:
        return None
    listing = Listing(graph, principal, draft, walker, query)
    if text := listing.answer(sure=asked):
        # The facts come from the whole graph; the reader has to be able to open every one that is cited.
        have = {a.id for a in draft.result.assertions}
        draft.result.assertions.extend(a for a in listing.used.values() if a.id not in have)
        return draft.finish(graph, principal, question, text, listed=True)
    if (
        may_abstain and (query.count or query.period or query.special) and listing.identified
    ):  # a sentence with some number or some other year in it would mislead
        return draft.abstain("Nothing of this kind was found in the documents, which does not prove that there is none.")
    return None


@dataclass
class Item:
    name: str
    id: str | None = None
    facts: list[tuple[Assertion, bool]] = field(default_factory=list)  # (fact, the item is its object)
    steps: list[tuple[Assertion, bool]] = field(default_factory=list)  # facts about what stands between the item and the question
    quotes: list[Cite] = field(default_factory=list)  # from lists in the text, the item's own line first
    note: str = ""
    via: str | None = None  # the listed item that this one replaced or was replaced by


class Listing:
    """One list question. `answer` returns the text, or None when the query cannot be answered from the graph or a list."""

    def __init__(self, graph: GraphStore, principal: Principal, draft: Draft, walker: Walker, query: ListQuery):
        self.graph, self.groups, self.draft, self.walker, self.q = graph, principal.groups, draft, walker, query
        self.entities = walker.entities
        self.names = NameFinder(self.entities, walker.named_in)
        self.used: dict[str, Assertion] = {}
        self.identified = False
        self.complete = False  # the items are those of one list, all of which was read

    def answer(self, sure: bool = True) -> str | None:
        amounts = self._amounts() if self.q.count else None
        if amounts:
            return amounts
        stated = self._stated() if self.q.count else []
        written = self._written_lists()
        listed = self._merge(written)
        found = self._from_graph()
        if written and self.q.count:
            stated = []
        items = self._merge([*found, *listed])
        if len(items) > len(listed):
            self.complete = False
        if not sure and (len(items) < 2 or self.q.count and not self.complete):
            self.draft.claims.clear()
            return None
        text = self._write(items) if items else None
        if text is None and not self.q.names and not self.q.conditions and self.q.kinds:
            text = self._of_type()
        return "\n".join(filter(None, [*stated, text])) or None

    # ---------- lists in the text ----------
    def _written_lists(self) -> list[Item]:
        """Items of every table and every stated list that is about the question. One long list beats remarks of one or two names."""
        chunks = [c.chunk for c in self.draft.result.chunks]
        titles = {c.chunk.document_id: c.document_title for c in self.draft.result.chunks}
        out: list[Item] = []
        whole: list[int] = []
        fitting: dict[str, list[tuple[int, list[Found]]]] = {}
        for table in read_tables(chunks, titles, self.draft.sources):
            reader = self._reader(table, chunks)
            if (found := reader.find()) is not None:
                fitting.setdefault(table.document_id, []).append((reader.strength, found))
        for tables in fitting.values():
            self.identified = True
            best = max(strength for strength, _ in tables)  # the other sheets of a file are about something else
            for found in [f for strength, f in tables if strength == best]:
                whole.append(len(found))
                out += [Item(f.name, quotes=f.quotes, note=f.note) for f in found]
        for document, title in titles.items():
            reader = TextReader(self.q, title, [c for c in chunks if c.document_id == document], self.draft.sources, self.names)
            for given in reader.find():
                out += [Item(f.name, quotes=f.quotes) for f in given.items]
                if given.stated == len(given.items):
                    whole.append(len(given.items))
        self.complete = bool(out) and max(whole, default=0) == len(self._merge(out))
        return out

    def _reader(self, table: Table, chunks: list[Chunk]) -> TableReader:
        return TableReader(self.q, table, [c for c in chunks if c.document_id == table.document_id], self.names.kind_of)

    def _amounts(self) -> str | None:
        """ "How many turbines are at X?", from a table of sites that has a column of units."""
        chunks = [c.chunk for c in self.draft.result.chunks]
        titles = {c.chunk.document_id: c.document_title for c in self.draft.result.chunks}
        for table in read_tables(chunks, titles, self.draft.sources):
            lines = []
            for name, number, quotes in (self._reader(table, chunks).amounts() or [])[:MAX_ITEMS]:
                if self.draft.add(f"{number} ({name})", "explicit", quotes):
                    lines.append(self.draft.render(self.draft.claims[-1]))
            if lines:
                return " ".join(lines)
        return None

    # ---------- the graph ----------
    def _from_graph(self) -> list[Item]:
        q = self.q
        if not q.conditions or not q.exact:
            return []
        if not self._answerable(q.conditions):
            return []
        self.identified = True
        sets = [self._meeting(c, q.kinds if n == 0 or q.kinds else None) for n, c in enumerate(q.conditions)]
        first = sets[0]
        for other in sets[1:]:
            twins = {self._key(i): i for i in other.values()}
            first = {
                k: Item(i.name, i.id, i.facts, [*i.steps, *twin.facts[:1], *twin.steps])
                for k, i in first.items()
                if (twin := twins.get(self._key(i)))
            }
        kept = [i for i in first.values() if self._says_rest(i) and (not q.special or self._is_called(i))]
        return sorted(kept, key=lambda i: (i.via is not None, -max(a.support for a, _ in i.facts), i.name.casefold(), i.id or ""))

    def _answerable(self, conditions: Iterable[Condition]) -> bool:
        """A relation without a name asks for "the founders" of everything; only one such question makes sense."""
        conditions = list(conditions)
        loose = [c for c in conditions if not c.anchors and c.inner is None]
        return not loose or len(conditions) == 1 and not self.q.names

    def _says_rest(self, item: Item) -> bool:
        """Every other condition of the question is in the evidence of the item."""
        facts = [a for a, _ in [*item.facts, *item.steps]]
        said = terms(
            " ".join(
                [item.name, *(f"{a.raw_predicate} {a.role or ''}" for a in facts), *(e.quote for a in facts for e in a.evidence)]
            )
        )
        return all(akin_to(w, said) for w in self.q.words) and all(
            y in said or (self.q.at or "").startswith(y) for y in self.q.years
        )

    def _is_called(self, item: Item) -> bool:
        """Does a text call it what the question calls it: its name, the fact, or a sentence that mentions it?"""
        if akin_to(self.q.head, terms(" ".join([item.name, *(e.quote for a, _ in item.facts for e in a.evidence)]))):
            return True
        seen = self.graph.mentions(item.id, self.groups, 10) if item.id else []
        return any(akin_to(self.q.head, terms(_around(m["context"], m["surface"]))) for m in seen)

    def _meeting(self, c: Condition, kinds: frozenset[str] | None) -> dict[str, Item]:
        """Entities that meet one condition, each with the facts that say so."""
        if c.inner is None:
            anchors, steps = self._same_things(c.anchors), {}
            if set(c.ask.ends) & set(PLACED):
                steps = self._places_within(anchors)
            return self._related(c.ask, anchors | steps.keys(), kinds, steps)
        between = self._meeting(c.inner, c.kinds)
        steps = {k: [*i.facts[:1], *i.steps] for k, i in between.items()}
        for k in list(steps):
            for twin in self._same_things(frozenset({k})):
                steps.setdefault(twin, steps[k])
        return self._related(c.ask, frozenset(steps), kinds, steps) if steps else {}

    def _same_things(self, ids: frozenset[str]) -> frozenset[str]:
        """A short name that can only mean the one thing asked about: facts on "Quillon" count for "Quillon Batteries"."""
        more = set(ids)
        for i in ids:
            me = self.entities.get(i)
            if me is None or len(ids) > 5 or len(me.name.split()) < 2:
                continue
            for e in self.entities.values():
                if e.id not in more and e.type == me.type and self._short_for(e.name) == me.name:
                    more.add(e.id)
        return frozenset(more)

    def _short_for(self, name: str) -> str | None:
        """The one longer name that begins with this one (or, for people, holds it). None when there are several."""
        form = name_form(name)
        if not hasattr(self, "_longer"):
            self._longer: dict[tuple[str, str], set[str]] = {}
            for e in self.entities.values():
                words = name_form(e.name).split()
                if e.type in PEOPLE | ORGS and len(words) > 1 and not any(w.isdigit() for w in words):
                    parts = words if e.type in PEOPLE else []
                    for short in {*parts, *(" ".join(words[:n]) for n in range(1, len(words)))}:
                        self._longer.setdefault((e.type, short), set()).add(e.name)
        longer = set().union(*(self._longer.get((t, form.strip()), set()) for t in ("PERSON", "ORGANIZATION")))
        return next(iter(longer)) if len(longer) == 1 else None

    def _places_within(self, places: frozenset[str]) -> dict[str, list[tuple[Assertion, bool]]]:
        """A town in the country asked about, with the fact that puts it there."""
        out: dict[str, list[tuple[Assertion, bool]]] = {}
        if not places:
            return out
        for a in self.graph.assertions(self.groups, entity_ids=set(places), relations={"LOCATED_IN", "PART_OF"}):
            inside = self.entities.get(a.subject_id)
            if a.object_id in places and inside and inside.type in PLACES and a.polarity != "negative" and len(out) < MAX_PLACES:
                out.setdefault(a.subject_id, [(a, False)])
        return out

    def _related(
        self, ask: Ask, anchors: frozenset[str], kinds: frozenset[str] | None, steps: dict[str, list[tuple[Assertion, bool]]]
    ) -> dict[str, Item]:
        ends = ask.ends if anchors else dict(list(ask.ends.items())[:1])  # without a name only the plain meaning is safe
        items: dict[str, Item] = {}
        offers = bool(anchors) and ends.get("DEVELOPS") == "O"
        wanted = {*ends, *([VERBAL] if offers else [])}
        for a in self.graph.assertions(self.groups, entity_ids=set(anchors) or None, relations=wanted):
            if a.relation not in wanted:
                continue
            if a.relation == VERBAL and VERBAL not in ends:
                if not _OFFERED.search(a.raw_predicate):
                    continue
                item_end = "S" if _TURNED.search(a.raw_predicate) else "O"
            elif a.relation == VERBAL:
                # Which of the two a verb such as "operator" puts first differs between sources; the kinds of the two ends tell.
                item_end = "SO"
            else:
                item_end = ends[a.relation]
            if a.polarity == "negative" or not a.object_id or not self._timely(a):
                continue
            if ask.words and a.relation in ends and not self.walker.titled(a, ask):
                continue
            for end, item, other in (("S", a.subject_id, a.object_id), ("O", a.object_id, a.subject_id)):
                entity = self.entities.get(item)
                if end not in item_end or entity is None or item in anchors or anchors and other not in anchors:
                    continue
                if item_end == "SO" and a.relation == VERBAL and not self._turned_right(a, ask, end):
                    continue
                if self._fits(entity, a, ask, ends, kinds):
                    found = items.setdefault(item, Item(entity.name, item, steps=steps.get(other, [])))
                    found.facts.append((a, end == "O"))
        if offers:
            self._same_line(items)
        if self.q.history:
            self._before_and_after(items, ask)
        return items

    def _turned_right(self, a: Assertion, ask: Ask, end: str) -> bool:
        """Between two things of one kind only the order of the fact tells who did it to whom."""
        mine, other = (a.subject_id, a.object_id) if end == "S" else (a.object_id, a.subject_id)
        if self.entities[mine].type != getattr(self.entities.get(other or ""), "type", None):
            return True
        wanted = ask.ends[VERBAL]
        turned = bool(_TURNED.search(a.raw_predicate))
        return wanted == "SO" or (end == wanted) != turned

    def _timely(self, a: Assertion) -> bool:
        if self.q.period and (first := (a.valid_from or "")[:4]):
            event = self.q.period[0] != self.q.period[1]
            if event:
                return self.q.period[0] <= first <= self.q.period[1]
        elif self.q.period and self.q.period[0] != self.q.period[1]:
            return False
        return self.q.history or self.walker.holds_then(a)

    def _same_line(self, items: dict[str, Item]) -> None:
        """Model 5, which replaced Model 4, is a product of the maker of Model 4. Only names of one line: a rival's product can
        replace one as well."""
        queue = list(items)
        while queue:
            known = queue.pop()
            for a in self.graph.assertions(self.groups, entity_ids={known}, relations={"SUCCEEDED_BY"}):
                other = a.object_id if a.subject_id == known else a.subject_id
                entity = self.entities.get(other or "")
                if a.relation != "SUCCEEDED_BY" or a.polarity == "negative" or entity is None or other in items:
                    continue
                if entity.type == self.entities[known].type and entity.name.split()[0] == items[known].name.split()[0]:
                    items[entity.id] = Item(entity.name, entity.id, [(a, other == a.object_id)], via=items[known].name)
                    queue.append(entity.id)

    def _before_and_after(self, items: dict[str, Item], ask: Ask) -> None:
        """ "Ann succeeded Bo as chief executive": Bo held the post too."""
        title = terms(ask.words)
        queue = [i for i in items if self.entities[i].type in PEOPLE]
        while queue:
            known = queue.pop()
            for a in self.graph.assertions(self.groups, entity_ids={known}, relations={"SUCCEEDED_BY"}):
                other = a.object_id if a.subject_id == known else a.subject_id
                entity = self.entities.get(other or "")
                if a.relation != "SUCCEEDED_BY" or a.polarity == "negative" or entity is None or other in items:
                    continue
                if entity.type in PEOPLE and title <= terms(" ".join([a.role or "", *(e.quote for e in a.evidence)])):
                    items[entity.id] = Item(entity.name, entity.id, [(a, other == a.object_id)])
                    queue.append(entity.id)

    def _fits(self, entity: Entity, a: Assertion, ask: Ask, ends: dict[str, str], kinds: frozenset[str] | None) -> bool:
        if _ADJECTIVE.search(entity.name):
            return False
        if kinds:
            # What a firm develops is a product even if extraction took its name for a firm.
            made = a.relation == "DEVELOPS" and ends.get("DEVELOPS") == "O" and entity.type not in RELATIONS["DEVELOPS"].target
            return entity.type in kinds or (made and bool(kinds & THINGS))
        return True

    # ---------- one thing, one item ----------
    def _key(self, item: Item) -> str:
        """The same for every name of one thing, as far as the graph or the names themselves tell."""
        form = name_form(item.name)
        if not hasattr(self, "_known"):
            self._known = {name_form(n): name_form(e.name) for e in self.entities.values() for n in (*e.aliases, e.name)}
        form = self._known.get(form, form)
        # "Lens" and "Lens Pro" are two products; only people and organisations go by a part of their name.
        longer = self._short_for(form) if self.q.kinds and self.q.kinds <= PEOPLE | ORGS else None
        return squash(longer) if longer else form

    def _merge(self, items: list[Item]) -> list[Item]:
        out: dict[str, Item] = {}
        for i in items:
            known = out.setdefault(self._key(i), i)
            if known is i:
                continue
            fuller = len(i.name) > len(known.name)
            facts = [*i.facts, *known.facts] if fuller else [*known.facts, *i.facts]
            known.facts = [f for n, f in enumerate(facts) if f not in facts[:n]]
            if fuller and squash(known.name) in squash(i.name):
                known.name = i.name
            known.quotes += [c for c in i.quotes if c not in known.quotes]
            known.note = known.note or i.note
            known.via = known.via and i.via
        return list(out.values())

    # ---------- writing ----------
    def _write(self, items: list[Item]) -> str | None:
        lines: list[str] = []
        found = 0
        for item in items:
            if len(lines) == MAX_ITEMS:
                found += 1
            elif self._add(item):
                found += 1
                note = f" (listed because it belongs to the same line as {item.via})" if item.via else ""
                lines.append(f"{len(lines) + 1}. {self.draft.render(self.draft.claims[-1])}{note}")
        return self._layout(lines, found)

    def _add(self, item: Item) -> bool:
        """One claim for the item: from its facts, or from its line in a list. Nothing is listed without a quote."""
        sources = self.draft.sources
        facts = [t for a, _ in item.facts if (t := sources.trusted(a))]
        for a in facts:
            sources.add_assertion(a)
        if item.steps:
            steps = [(t, o) for a, o in item.steps if (t := sources.trusted(a))]
            if not facts or len(steps) < len(item.steps):
                return False
            cited = []
            for a, _ in [(facts[0], False), *steps]:
                sources.add_assertion(a)
                self.used[a.id] = a
                cited.append((a.evidence[0].chunk_id, a.evidence[0].quote))
            return self.draft.add(item.name, "inferred", list(dict.fromkeys(cited)))
        ends = {a.id: o for a, o in item.facts}
        for a in facts:
            if self.draft.add_assertion(a, object_first=ends[a.id]):
                self.used[a.id] = a
                return True
        quotes = [c for c in item.quotes if sources.trusted_quote(*c)][:2]
        return bool(quotes) and self.draft.add(f"{item.name} ({item.note})" if item.note else item.name, "explicit", quotes)

    # ---------- by type only ----------
    def _of_type(self) -> str | None:
        if self.q.words or self.q.years or self.q.period:
            return None
        self.identified = True
        entities = [e for e in self.entities.values() if e.type in (self.q.kinds or ())]
        entities.sort(key=lambda e: (-e.document_count, -e.mention_count, e.name.casefold(), e.id))
        lines: list[str] = []
        found = 0
        for e in entities:
            if len(lines) == MAX_ITEMS:
                found += 1
                continue
            for m in self.graph.mentions(e.id, self.groups, 5):
                quote = _around(m["context"], m["surface"])
                if gives_orders(m["context"]):
                    continue
                source = Evidence(
                    id="", assertion_id="", document_id=m["document_id"], document_title=m["document_title"],
                    chunk_id=m["chunk_id"], page=m["page"], quote=quote, confidence=1.0, extractor="mention",
                )  # fmt: skip
                self.draft.sources.add_evidence(source)
                if self.draft.add(e.name, "explicit", [(m["chunk_id"], quote)]):
                    found += 1
                    lines.append(f"{len(lines) + 1}. {self.draft.render(self.draft.claims[-1])}")
                    break
        return self._layout(lines, found)

    def _layout(self, lines: list[str], found: int) -> str | None:
        if not lines:
            return None
        head = f"{found} found in the documents" + (f" (the first {len(lines)} are listed)" if found > len(lines) else "")
        note = [] if self.complete else [PARTIAL if self.q.count else OPEN]
        return "\n".join([f"{head}:", *lines, *note])

    # ---------- a number that a document gives ----------
    def _stated(self) -> list[str]:
        """ "Orchid employs 300 people" says more than the two people whose names were found."""
        forms = self.walker.q.forms
        out: list[str] = []
        if not self.q.head or not forms or self.q.years or self.walker.q.at:
            return out
        for chunk, s in self.draft.sources.trusted_sentences():
            near = NUMBER_PHRASE.finditer(s)
            if (
                len(out) < MAX_STATED
                and any(f in squash(s) for f in forms)
                and any(akin_to(self.q.head, terms(m.group(1))) for m in near)
            ):
                said = terms(s)
                if all(akin_to(w, said) for w in self.q.words) and self.draft.add(
                    f"“{' '.join(s.split())}”", "explicit", [(chunk, s)]
                ):
                    out.append(self.draft.render(self.draft.claims[-1]))
        return out


def _around(context: str, surface: str) -> str:
    """The sentence of the context window that holds the name, without the words the window cut in half."""
    words = context.strip()
    if words != surface:
        start, end = context.find(" ") + 1, context.rfind(" ")
        at = context.find(surface)
        words = context[start if start <= at else 0 : end if end >= at + len(surface) else len(context)]
    return next((s for s in sentences(words) if surface in s), surface)
