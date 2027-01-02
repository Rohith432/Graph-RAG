"""Answers to "which ..." and "how many ..." read from the whole visible graph, because the best few passages cannot be counted."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..interfaces import GraphStore
from ..models import Answer, Assertion, Entity, Evidence, Principal
from ..ontology import RELATIONS
from .asks import Ask
from .chain import ORGS, PEOPLE, PLACES, THINGS, Walker, kinds_of
from .draft import Draft
from .evidence import gives_orders
from .text import Question, read_question, sentences, squash, terms

MAX_ITEMS = 25
MAX_STATED = 2
PARTIAL = "Counted from what was found in the documents, which may not be everything."

_COUNT = re.compile(r"\bhow many\b|\bnumber of\b|\bcount\b", re.I)
_PHRASE = re.compile(
    r"\b(?:how many|number of|count|which|what|list|name|show|give me|all|every|who are)\s+"
    r"((?:(?:all|the|of|every|me|different|other|us)\s+)*[\w-]+(?:\s+[\w-]+){0,3})",
    re.I,
)
_PHRASE_END = re.compile(
    r"\b(?:is|are|was|were|does|do|did|has|have|had|can|that|which|who|whose|of|at|in|on|by|from|with|for|to|there|mentioned|named)\b",
    re.I,
)
# Narrower than chain.kinds_of: "projects" should not list every tool.
_NARROW = [
    (r"projects?", frozenset({"PROJECT"})),
    (r"technolog(?:y|ies)|programming languages?", frozenset({"TECHNOLOGY"})),
    (r"products?", frozenset({"PRODUCT"})),
    (r"events?|conferences?|meetings?|workshops?", frozenset({"EVENT"})),
    (r"papers?|books?|publications?|articles?", frozenset({"WORK"})),
    (r"concepts?", frozenset({"CONCEPT"})),
]  # fmt: skip
# Words that hold a list question together and say nothing about which items are wanted.
_FILLER = terms(
    "wholly fully mentioned named listed appear appears found there total altogether exist documents files corpus different other count number list"
)
# "X sells Y" and the like are kept as OTHER; they count when products of X are asked for. "supplied by" turns the ends round.
_OFFERED = re.compile(
    r"\b(?:sells?|sold|selling|offers?|offered|markets|marketed|supplie[sd]|supplier of|ships?|shipped|launch(?:es|ed)|releas(?:es|ed)|introduc(?:es|ed)"
    r"|unveil(?:s|ed)|makes?|made|maker of|manufactur\w+|produc(?:es|ed|er of)|designs|designed|develops?|developed|builds?|built|delivers?|delivered)\b",
    re.I,
)
_TURNED = re.compile(r"\b(?:by|from)$", re.I)
_HAVE = re.compile(r"\b(?:have|has|had|includes?|contains?|comprises?)\b", re.I)
_PLACE_RELATIONS = {"HEADQUARTERED_IN": "S", "LOCATED_IN": "S"}
_NUMBER = r"(?:\d{1,3}(?:[,.]\d{3})+|\d+|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozens?|hundreds?|thousands?)"


def counts(question: str) -> bool:
    return bool(_COUNT.search(question))


def list_answer(graph: GraphStore, principal: Principal, draft: Draft, *, may_abstain: bool) -> Answer | None:
    """The best passages need not be about the question, so their strength is not checked. None leaves it to the usual ways."""
    question = read_question(draft.result.question, draft.result.entities)
    listing = Listing(graph, principal, draft, Walker(graph, principal, draft.result, draft.sources, question), question)
    if text := listing.answer():
        return draft.finish(graph, principal, question, text)
    if may_abstain and listing.count and listing.identified:  # a sentence with some number in it would be a wrong total
        return draft.abstain("Nothing of this kind was found in the documents, which does not prove that there is none.")
    return None


@dataclass
class Item:
    id: str
    name: str
    facts: list[tuple[Assertion, bool]]  # (fact, the item is its object)
    via: Item | None = None  # the listed item that this one replaced or was replaced by


class Listing:
    """One list question. `answer` returns the text, or None when the relation or the type of thing cannot be told."""

    def __init__(self, graph: GraphStore, principal: Principal, draft: Draft, walker: Walker, question: Question):
        self.graph, self.groups, self.draft, self.walker, self.q = graph, principal.groups, draft, walker, question
        self.count = counts(question.text)
        self.noun, self.kinds = self._subject()
        self.identified = False

    def _subject(self) -> tuple[str, frozenset[str] | None]:
        m = _PHRASE.search(self.q.text)
        if not m:
            return "", None
        phrase = _PHRASE_END.split(re.sub(r"^(?:(?:all|the|of|every|me|us)\s+)+", "", m.group(1), flags=re.I))[0].strip()
        for pattern, kinds in _NARROW:
            if re.search(rf"\b(?:{pattern})$", phrase, re.I):
                return phrase, kinds
        return phrase, kinds_of(phrase)

    def answer(self) -> str | None:
        anchors = {x.entity.id for x in self.q.links}
        if len({x.matched_text.casefold() for x in self.q.links}) > 1 or not self._one_relation() or self.walker.clause:
            return None  # several conditions: following the chain answers those
        known = {squash(x.matched_text) for x in self.q.links}
        if any(not any(squash(n) in k or k in squash(n) for k in known) for n in self.q.names):
            return None  # a name that is no entity here cannot be used as a condition
        stated = self._stated() if self.count else []
        items = self._related(anchors)
        text = self._write(items) if items else None
        if text and not self.count and (more := self._enumerated(items, anchors)):
            text += f"\nThe documents also give this list: {more}"
        if text is None and not self.q.links and not self.walker.asks and self.kinds:
            text = self._of_type()
        return "\n".join(filter(None, [*stated, text])) or None

    def _one_relation(self) -> bool:
        """ "Which subsidiaries does X own?" asks for one relation in two words."""
        ends = [a.ends for a in self.walker.asks]
        return all(e == ends[0] for e in ends)

    # ---------- through a relation ----------
    def _related(self, anchors: set[str]) -> list[Item]:
        if self.walker.asks:
            ask = self.walker.asks[0]
            ends = ask.ends if anchors else dict(list(ask.ends.items())[:1])  # without a name only the plain meaning is safe
        elif anchors and self.kinds and {x.entity.type for x in self.q.links} <= PLACES:
            ask, ends = None, _PLACE_RELATIONS  # "How many companies are in Oslo?"
        elif anchors and self.kinds and _HAVE.search(self.q.text):
            ask, ends = None, {"PART_OF": "S"}  # "Which departments does X have?"
        else:
            return []
        self.identified = True
        entities = self.graph.entities(self.groups)
        items: dict[str, Item] = {}
        offers = bool(anchors) and ends.get("DEVELOPS") == "O"
        for a in self.graph.assertions(
            self.groups, entity_ids=anchors or None, relations={*ends, *(["OTHER"] if offers else [])}
        ):
            if a.relation == "OTHER":
                if not offers or not _OFFERED.search(a.raw_predicate):
                    continue
                item_end = "S" if _TURNED.search(a.raw_predicate) else "O"
            else:
                item_end = ends[a.relation]
            if a.polarity == "negative" or not a.object_id or not self._holds(a) or ask and not self.walker.titled(a, ask):
                continue
            for end, item, other in (("S", a.subject_id, a.object_id), ("O", a.object_id, a.subject_id)):
                entity = entities.get(item)
                if end not in item_end or entity is None or item in anchors or anchors and other not in anchors:
                    continue
                if self._fits(entity, a, ask, ends):
                    items.setdefault(item, Item(item, entity.name, [])).facts.append((a, end == "O"))
        if offers:
            self._same_line(items, entities)
        return sorted(
            items.values(), key=lambda i: (i.via is not None, -max(a.support for a, _ in i.facts), i.name.casefold(), i.id)
        )

    def _same_line(self, items: dict[str, Item], entities: dict[str, Entity]) -> None:
        """Model 5, which replaced Model 4, is a product of the maker of Model 4. Only names of one line: a rival's product can
        replace one as well."""
        queue = list(items.values())
        while queue:
            known = queue.pop()
            for a in self.graph.assertions(self.groups, entity_ids={known.id}, relations={"SUCCEEDED_BY"}):
                other = a.object_id if a.subject_id == known.id else a.subject_id
                entity = entities.get(other or "")
                if a.relation != "SUCCEEDED_BY" or a.polarity == "negative" or entity is None or other in items:
                    continue
                if entity.type == entities[known.id].type and entity.name.split()[0] == known.name.split()[0]:
                    items[other] = Item(other, entity.name, [(a, other == a.object_id)], via=known)
                    queue.append(items[other])

    def _fits(self, entity: Entity, a: Assertion, ask: Ask | None, ends: dict[str, str]) -> bool:
        if self.kinds:
            # What a firm develops is a product even if extraction took its name for a firm.
            made = a.relation == "DEVELOPS" and ends.get("DEVELOPS") == "O" and entity.type not in RELATIONS["DEVELOPS"].target
            return entity.type in self.kinds or (made and bool(self.kinds & THINGS))
        if ask and kinds_of(ask.words) in (PEOPLE, ORGS):  # "List the founders": a firm can be one too
            relation = RELATIONS[a.relation]
            return entity.type in (relation.source if ends[a.relation] == "S" else relation.target)
        return True

    def _holds(self, a: Assertion) -> bool:
        """True at the time asked about, and with every other condition of the question in its evidence."""
        rest = self.walker.rest - terms(self.noun) - _FILLER
        said = terms(" ".join([a.raw_predicate, a.role or "", *(e.quote for e in a.evidence)]))
        return self.walker.holds_then(a) and rest <= said

    def _write(self, items: list[Item]) -> str | None:
        lines: list[str] = []
        found = 0
        for item in items:
            for a, item_is_object in item.facts:
                trusted = self.draft.sources.trusted(a)
                if trusted is None:
                    continue
                if len(lines) < MAX_ITEMS:
                    self.draft.sources.add_assertion(trusted)
                    if not self.draft.add_assertion(trusted, object_first=item_is_object):
                        continue
                    note = f" (listed because it belongs to the same line as {item.via.name})" if item.via else ""
                    lines.append(f"{len(lines) + 1}. {self.draft.render(self.draft.claims[-1])}{note}")
                found += 1
                break
        return self._layout(lines, found)

    # ---------- by type only ----------
    def _of_type(self) -> str | None:
        if self.walker.rest - terms(self.noun) - _FILLER:
            return None
        self.identified = True
        entities = [e for e in self.graph.entities(self.groups).values() if e.type in (self.kinds or ())]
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
        return "\n".join([f"{head}:", *lines, *([PARTIAL] if self.count else [])])

    # ---------- a list that a document gives ----------
    def _enumerated(self, items: list[Item], anchors: set[str]) -> str | None:
        """ "Two subsidiaries: Alder and Birch", when the graph holds only one of the two."""
        head = self.noun.split()[-1:] or [""]
        listed = {i.id for i in items}
        for chunk, s in self.draft.sources.trusted_sentences():
            lead = re.search(rf"\b{re.escape(head[0])}(?::| are| include| such as)\s", s, re.I) if head[0] else None
            sources = self.draft.sources.by_id
            same = [x for x in sources.values() if x.document_id == sources[chunk].document_id]
            about = squash(" ".join([same[0].document_title, *(x.text or "" for x in same)]))
            if lead is None or not any(f in about for f in self.q.forms):
                continue
            named = {e.id for e in self.walker.named_in(s[lead.end() :]) if not self.kinds or e.type in self.kinds} - anchors
            if named & listed and named - listed and self.draft.add(f"“{' '.join(s.split())}”", "explicit", [(chunk, s)]):
                return self.draft.render(self.draft.claims[-1])
        return None

    # ---------- a number that a document gives ----------
    def _stated(self) -> list[str]:
        """ "Orchid employs 300 people" says more than the two people whose names were found."""
        head = terms(self.noun.split()[-1]) if self.noun else set()
        forms = self.q.forms
        out: list[str] = []
        if not head or not forms:
            return out
        for chunk, s in self.draft.sources.trusted_sentences():
            near = re.finditer(rf"\b(?!(?:1[5-9]|20)\d\d\b){_NUMBER}\b((?:\s+[\w-]+){{1,3}})", s, re.I)
            if len(out) < MAX_STATED and any(f in squash(s) for f in forms) and any(head & terms(m.group(1)) for m in near):
                said = terms(s)
                if self.walker.rest - terms(self.noun) - _FILLER <= said and self.draft.add(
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
