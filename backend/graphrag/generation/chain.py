"""Answers a question by following assertions: from an entity it names, over the relations it asks for, to the unknown."""

from __future__ import annotations

import re
from dataclasses import dataclass, field, replace
from functools import cached_property

from ..interfaces import GraphStore
from ..models import Assertion, Entity, Principal, RetrievalResult
from ..ontology import RELATIONS
from .asks import Ask, Span, nesting, read_asks, same_matter
from .evidence import Sources, known_assertions
from .statements import statement
from .text import GENERIC, Question, name_form, squash, terms

MAX_STEPS = 4
BEAM = 60
# Share of the question's other content words that the evidence has to contain.
MIN_COVERED = 0.5
ORGS, PEOPLE, PLACES = frozenset({"ORGANIZATION"}), frozenset({"PERSON"}), frozenset({"LOCATION"})
THINGS = frozenset({"PRODUCT", "TECHNOLOGY", "PROJECT", "WORK", "CONCEPT"})
_KINDS: list[tuple[str, frozenset[str]]] = [
    (r"compan(?:y|ies)|firms?|organi[sz]ations?|business(?:es)?|manufacturers?|suppliers?|vendors?|investors?|agenc(?:y|ies)|institut\w+"
     r"|authorit(?:y|ies)|universit(?:y|ies)|hospitals?|banks?|groups?|charit(?:y|ies)|operators?|start-?ups?|employers?|subsidiar(?:y|ies)|rivals?|competitors?", ORGS),
    (r"lead [a-z]+|person|people|man|woman|official|engineers?|scientists?|researchers?|employees?|authors?|inspector|brother|sister|winner|founders?|ceo"
     r"|chief executive|directors?|managers?|leaders?", PEOPLE),
    (r"cit(?:y|ies)|towns?|countr(?:y|ies)|places?|locations?|regions?|villages?", PLACES),
    (r"software|products?|tools?|databases?|controllers?|engines?|librar(?:y|ies)|systems?|components?|technolog(?:y|ies)|platforms?|projects?"
     r"|simulators?|applications?|apps?|devices?|machines?|models?|robots?|programs?|solvers?|protocols?|services?", THINGS),
]  # fmt: skip
# Whoever holds one of these leads the whole; "head of sales" does not.
_TOP_ROLE = re.compile(
    r"(?:the )?(?:(?:chief executive|managing|executive|general)(?: (?:officer|director|manager))?|ceo|president|director(?:[- ]general)?"
    r"|head|boss|leader|lead|manager)",
    re.I,
)
_FORMER = re.compile(r"\b(?:former(?:ly)?|ex|previous(?:ly)?|outgoing|retired|until|used to)\b", re.I)
_NEXT = re.compile(r"\b(?:next|incoming|new|designate|appointed|named|successor|will)\b", re.I)
# Different relations that answer the same question about who is in charge, or whose it is, now.
_SAME_QUESTION = (frozenset({"LEADS", "HAS_CEO"}), frozenset({"SUBSIDIARY_OF", "ACQUIRED"}))
_TITLE_FREE = frozenset(terms("lead leads leader head boss maintainer developer"))


def kinds_of(noun_phrase: str) -> frozenset[str] | None:
    """Entity types the last telling noun of a phrase allows, or None when it says nothing."""
    best: tuple[int, frozenset[str]] | None = None
    for pattern, kinds in _KINDS:
        for m in re.finditer(rf"\b(?:{pattern})\b", noun_phrase, re.I):
            if best is None or m.start() > best[0]:
                best = (m.start(), kinds)
    return best[1] if best else None


def wants_list(question: str) -> bool:
    """ "Which tools does X make?", but not "Which firm makes X?"."""
    head = re.search(r"\b(?:which|what)\s+([a-z-]+)(?:\s+([a-z-]+))?(?:\s+([a-z-]+))?", question, re.I)
    for word in head.groups() if head else ():
        if not word or word.lower() in ("is", "was", "has", "does"):
            break
        if re.search(r"[^sui]s$", word):
            return True
        if kinds_of(word):
            break
    return bool(re.search(r"\bwho (?:are|were)\b|\b(?:list|name) (?:all|the)\b|\ball\b", question, re.I))


def last_clause(question: str) -> re.Match[str] | None:
    """The innermost "<noun> that ..." of a question, when it has one."""
    found = [m for m in re.finditer(r"\b([\w-]+)\s+(that|which|who|whose)\s+(?=\w)", question) if m.start() > 3]
    return found[-1] if found else None


@dataclass(frozen=True)
class State:
    at: str
    used: frozenset[int] = frozenset()
    steps: tuple[tuple[Assertion, bool], ...] = ()  # (fact, the walk entered it at its object)
    seen: frozenset[str] = frozenset()
    bridge: tuple[str, str] | None = None  # (chunk id, sentence) that led to the first entity
    last: int | None = None  # the ask that the last move used
    free: int = 0
    score: float = 0.0


@dataclass
class Found:
    """`ends`: the entities (or dates) that answer the question, each with its chain."""

    ends: list[tuple[str, State]] = field(default_factory=list)
    unclear: bool = False  # several holders of one position, and nothing says which of them holds it now


class Walker:
    def __init__(self, graph: GraphStore, principal: Principal, result: RetrievalResult, sources: Sources, question: Question):
        self.graph, self.groups, self.sources, self.q = graph, principal.groups, sources, question
        self.open = {c.chunk.id for c in result.chunks}
        self.own = {a.id: a for a in known_assertions(result)}
        self.entities: dict[str, Entity] = graph.entities(self.groups)
        self.facts: dict[str, list[Assertion]] = {}
        text = question.text
        self.spans: list[Span] = []
        for form in {*(x.matched_text for x in question.links), *question.names}:
            self.spans += [m.span() for m in re.finditer(rf"(?<!\w){re.escape(form)}(?!\w)", text, re.I)]
        self.asks = read_asks(text, self.spans, question.expects == "when")
        self.choices = self._choices()
        asked = {t for a in self.asks for t in terms(a.words)}
        # The year is checked against each fact (see _untimely), so the words need not repeat it.
        self.rest = frozenset(
            t for t in question.attributes if t not in asked and not (self.asks and t == (question.at or "")[:4])
        )
        self.clause = last_clause(text)
        outer = text[: self.clause.end(1)] if self.clause else text
        self.main = terms(outer) | {t for a in self.asks if a.trailing for t in terms(a.words)}
        self.nested = len(self.asks) > 1 or self.clause is not None
        self.wanted = self._wanted()
        self.plural = wants_list(text)

    def _choices(self) -> frozenset[str]:
        """ "Which of A and B runs C?": the answer is A or B, although the question names both."""
        offered = re.search(r"\bwhich (?:one )?of\b", self.q.text, re.I)
        if not offered or not self.asks:
            return frozenset()
        at = {x.entity.id: self.q.text.find(x.matched_text) for x in self.q.links}
        found = frozenset(i for i, start in at.items() if offered.end() <= start < self.asks[0].start)
        return found if 1 < len(found) < len(at) else frozenset()

    def _wanted(self) -> frozenset[str] | None:
        text = self.q.text
        if self.q.expects == "where":
            return PLACES
        head = re.search(r"\b(?:which|what)\s+((?:[\w-]+\s+){0,3}[\w-]+)", text, re.I)
        if self.q.expects is None and head:
            verb = min((a.start for a in self.asks if a.start > head.start(1)), default=len(text))
            phrase = text[head.start(1) : min(head.end(1), verb)]
            phrase = re.split(r"\b(?:is|are|was|were|does|do|did|has|have|had|that|which|of|at|in|the|an?)\b", phrase)[0]
            kinds = kinds_of(phrase)
            if kinds:  # the type says it already
                self.rest -= terms(phrase)
            return kinds
        if self.q.expects == "who":
            outer = min(self.asks, key=lambda a: a.start, default=None)
            relation, ends = next(iter(outer.ends.items())) if outer else ("", "")
            if len(ends) != 1:
                return PEOPLE | ORGS
            kinds = RELATIONS[relation].source if ends == "S" else RELATIONS[relation].target
            return kinds & (PEOPLE | ORGS) or PEOPLE | ORGS
        return None

    # ---------- facts ----------
    def about(self, entity: str) -> list[Assertion]:
        """Facts on an entity whose evidence the reader has in front of them: retrieved facts, and facts that the
        retrieved chunks state. Others exist in the graph, but a citation to them could not be opened from this result."""
        if entity not in self.facts:
            out = {a.id: a for a in self.own.values() if entity in (a.subject_id, a.object_id)}
            for a in self.graph.assertions(self.groups, entity_ids={entity}):
                if a.id not in out and (evidence := [e for e in a.evidence if e.chunk_id in self.open]):
                    out[a.id] = a.model_copy(update={"evidence": evidence})
            self.facts[entity] = [t for a in out.values() if (t := self.sources.trusted(a))]
        return self.facts[entity]

    def _words(self, state: State) -> tuple[set[str], set[str]]:
        """Terms of the chain itself, and terms of the chunks it rests on."""
        near, chunks = [], set()
        for a, _ in state.steps:
            near += [statement(a), a.raw_predicate, *(e.quote for e in a.evidence[:3])]
            chunks |= {e.chunk_id for e in a.evidence[:3]}
            near += [n for i in (a.subject_id, a.object_id) if i in self.entities for n in self.entities[i].aliases]
        if state.bridge:
            near.append(state.bridge[1])
            chunks.add(state.bridge[0])
        far = [f"{s.document_title} {s.text or ''}" for c in chunks if (s := self.sources.by_id.get(c))]
        return terms(" ".join(near)), terms(" ".join(far))

    # ---------- search ----------
    def solve(self) -> Found:
        if self.q.expects == "number" or not self.entities:
            return Found()
        best: dict[str, State] = {}
        anchors = [
            (x.entity.id, s)
            for x in self.q.links
            for s in self.spans
            if self.q.text[slice(*s)] == x.matched_text and x.entity.id not in self.choices
        ]
        if self.asks:
            for entity, span in anchors:
                self._walk([State(entity, seen=frozenset({entity}))], nesting(self.asks, self.q.text, span), best)
        if not best:
            self._walk(*self._bridges(), best)
        return self._choose(best)

    def _walk(self, states: list[State], order: list[int], best: dict[str, State]) -> None:
        for _ in range(MAX_STEPS):
            grown = [n for s in states for n in self._moves(s, order)]
            for s in grown:
                self._judge(s, order, best)
            states = sorted(grown, key=lambda s: -s.score)[:BEAM]

    def _moves(self, state: State, order: list[int]) -> list[State]:
        out = []
        pending = [i for i in order if i not in state.used]
        for a in self.about(state.at):
            cost = self._untimely(a)
            if a.polarity == "negative" or cost is None:
                continue
            for here, there, end in ((a.subject_id, a.object_id, "O"), (a.object_id, a.subject_id, "S")):
                if here != state.at:
                    continue
                goal = there or a.object
                step = replace(state, at=goal, steps=(*state.steps, (a, end == "S")), seen=state.seen | {goal})
                for i in pending:
                    ask = self.asks[i]
                    if a.relation not in ask.ends or not self.titled(a, ask):
                        continue
                    # The first relation is what the word means; the others are looser readings of it.
                    cost_here = cost + 0.3 * pending.index(i) + (0.15 if a.relation != next(iter(ask.ends)) else 0)
                    if end in ask.ends[a.relation] and goal not in state.seen:
                        out.append(replace(step, used=state.used | {i}, last=i, score=state.score + 1 - cost_here))
                    # "the founder of X who later led Y": the second relation describes the entity already reached.
                    elif _other(end) in ask.ends[a.relation] and i != order[-1] and state.steps and self._gain(a, state):
                        stay = replace(step, at=state.at, seen=state.seen | {goal}, used=state.used | {i})
                        out.append(replace(stay, score=state.score + 0.8 - cost_here))
                # A hop that no relation word asks for needs a question with room for it, and a reason in its wording.
                gain = self._gain(a, state) if self.nested and state.free < 1 and there and goal not in state.seen else 0
                if gain or (self.nested and state.free < 1 and there and goal not in state.seen and a.relation == "OTHER"):
                    out.append(replace(step, free=1, last=None, score=state.score + (0.2 if gain else -0.2) - cost))
        return out

    def _gain(self, a: Assertion, state: State) -> int:
        new = terms(" ".join([statement(a), a.raw_predicate, a.evidence[0].quote]))
        names = {t for n in self.q.names for t in terms(n)}
        names -= {t for i in state.seen & self.q.linked_ids for t in terms(self.name(i))}
        names -= {t for x in self.q.links if x.entity.id in state.seen for t in terms(x.matched_text)}
        return len(new & (self.rest | names) - self._words(state)[0])

    def titled(self, a: Assertion, ask: Ask) -> bool:
        """A title in the question ("president", "chief executive") has to be the title in the source, and a fact without a type has to
        speak of the same thing."""
        if a.relation == "OTHER":
            return same_matter(ask.words, f"{a.raw_predicate} {a.role or ''}")
        title = terms(ask.words)
        if len(title) == 1:
            title -= _TITLE_FREE
        if a.relation not in ("LEADS", "WORKS_FOR", "HAS_CEO", "DEVELOPS") or kinds_of(ask.words) != PEOPLE:
            return True
        if a.relation == "HAS_CEO" and title <= terms("chief executive officer ceo director"):
            return "direct" not in {t[:6] for t in title} or bool(title & terms(a.role or ""))
        if a.relation == "LEADS" and not title:
            return True
        said = terms(a.role) if a.role else terms(a.evidence[0].quote)
        return title <= said if title else a.relation != "WORKS_FOR"

    def _untimely(self, a: Assertion) -> float | None:
        """Cost of a fact that may not hold at the time the question is about; None when it certainly does not."""
        ended = a.status == "superseded" or bool(a.valid_to)
        at = self.q.at
        if at and (a.valid_from or a.valid_to):
            n = min(len(at), *(len(v) for v in (a.valid_from, a.valid_to) if v))
            # Something that ended in January no longer holds "since January".
            last = a.valid_to[:n] if a.valid_to else "9999"
            inside = (a.valid_from or "")[:n] <= at[:n] and (at[:n] < last or self.q.dated_event and at[:n] == last)
            return -0.1 if inside else None
        if at and self.q.dated_event and not ended:  # "Who bought X in 2015?" is not answered by a purchase in 2021
            years = set(re.findall(r"\b(?:1[5-9]|20)\d\d\b", a.evidence[0].quote))
            if years and at[:4] not in years:
                return None
        if self.q.tense == "past":
            return 0.0 if ended else 0.4
        return 0.5 if ended and self.q.tense == "now" and not at else 0.0

    def holds_then(self, a: Assertion) -> bool:
        """Does the fact fit the time the question is about?"""
        cost = self._untimely(a)
        return cost is not None and cost < 0.4

    def _judge(self, state: State, order: list[int], best: dict[str, State]) -> None:
        a, _ = state.steps[-1]
        if order and state.last != order[-1] or not order and not state.bridge:
            return
        near, far = self._words(state)
        cost = 0.0
        for i in order:
            if i not in state.used:
                words = terms(self.asks[i].words)
                if not words <= near:
                    return
                cost += 0.3
        literal = a.literal and state.at == a.object
        if literal != (self.q.expects == "when") or (
            state.at not in self.choices if self.choices else state.at in self.q.linked_ids
        ):
            return
        kind = self.entities[state.at].type if state.at in self.entities else None
        if not literal and (kind is None or (self.wanted and kind not in self.wanted)):
            return
        names = [t for n in self.q.names for t in terms(n)]
        if not self.choices and any(
            t not in near | far and not any(t in terms(x.matched_text) for x in self.q.links) for t in names
        ):
            return
        for x in self.q.links:  # every name in the question has to play a part
            if x.entity.id not in state.seen | self.choices and not terms(x.matched_text) <= near:
                if not terms(x.matched_text) <= far:
                    return
                cost += 0.2
        if self.rest:
            share = sum(1.0 if t in near else 0.5 if t in far else 0.0 for t in self.rest) / len(self.rest)
            if share < MIN_COVERED:
                return
            cost += 0.6 * (1 - share)
            main = {t for t in self.rest & self.main if not t.isdigit()} if self.clause else set()
            if main and len(main & near) < MIN_COVERED * len(main):
                return
        score = state.score - cost - 0.05 * len(state.steps) + 0.02 * min(a.support, 5)
        if state.at not in best or best[state.at].score < score:
            best[state.at] = replace(state, score=score)

    def _bridges(self) -> tuple[list[State], list[int]]:
        """Entities named in a sentence that says what the innermost clause says, for clauses the graph does not hold."""
        text = self.q.text
        if self.clause is None:
            return [], []
        cut = self.clause.end()
        kind = kinds_of(self.clause.group(1)) or (PEOPLE if self.clause.group(2) == "who" else None)
        outer = [i for i, a in enumerate(self.asks) if a.start < cut or a.trailing]
        inner = terms(text[cut:]) - GENERIC - {t for i in outer for t in terms(self.asks[i].words)}
        scored = []
        for chunk, s in self.sources.trusted_sentences():
            share = len(terms(s) & inner) / max(1, len(inner))
            if share >= 0.5:
                scored.append((share, chunk, s))
        states = []
        for share, chunk, s in sorted(scored, key=lambda x: -x[0])[:5]:
            for e in self.named_in(s):
                if e.id not in self.q.linked_ids and (kind is None or e.type in kind):
                    states.append(State(e.id, seen=frozenset({e.id}), bridge=(chunk, s), score=share))
        return states[:BEAM], [
            *reversed([i for i in outer if not self.asks[i].trailing]),
            *(i for i in outer if self.asks[i].trailing),
        ]

    def named_in(self, text: str) -> list[Entity]:
        flat = squash(text)
        best: dict[str, tuple[int, int]] = {}  # entity id -> (position among its names, length) of the first name that occurs
        for word in set(flat.split()):
            for position, form, eid in self._forms.get(word, ()):
                if form in flat:
                    best[eid] = min(best.get(eid, (position, len(form))), (position, len(form)))
        return [self.entities[eid] for eid in sorted(best, key=lambda eid: (-best[eid][1], eid))]

    @cached_property
    def _forms(self) -> dict[str, list[tuple[int, str, str]]]:
        """First word of a name -> (position among the entity's names, name, entity id)."""
        index: dict[str, list[tuple[int, str, str]]] = {}
        for eid, e in self.entities.items():
            for position, name in enumerate((e.name, *e.aliases)):
                form = name_form(name)
                if words := form.split(maxsplit=1):
                    index.setdefault(words[0], []).append((position, form, eid))
        return index

    def _choose(self, best: dict[str, State]) -> Found:
        ranked = sorted((self._successor(*kv) for kv in best.items()), key=lambda kv: (-kv[1].score, kv[0]))
        if not ranked:
            return Found()
        top = ranked[0][1].score
        kept: list[tuple[str, State]] = []
        for end, state in ranked:
            if state.score < top - (0.45 if self.plural else 0.12) or len(kept) == (8 if self.plural else 3):
                break
            name = terms(self.name(end))
            if not any(name <= terms(self.name(k)) or terms(self.name(k)) <= name for k, _ in kept if k in self.entities):
                kept.append((end, state))
        return self._holders(kept) or Found(kept)

    def _holders(self, kept: list[tuple[str, State]]) -> Found | None:
        """Who leads or owns it now, from every relation that says so and every readable document, not only the best passages."""
        steps = kept[0][1].steps
        if len(self.asks) != 1 or len(steps) > 1 or kept[0][1].bridge or self.q.tense != "now" or self.q.at or self.choices:
            return None
        found, entered_at_object = steps[0]
        family = next((f for f in _SAME_QUESTION if found.relation in f and f & set(self.asks[0].ends)), None)
        anchor = found.object_id if entered_at_object else found.subject_id
        if family is None or anchor is None:
            return None
        ask, facts = self.asks[0], {a.id: a for _, s in kept for a, _ in s.steps}
        for a in self.graph.assertions(self.groups, entity_ids={anchor}, relations=set(family & set(ask.ends))):
            if a.relation in family & set(ask.ends) and a.id not in facts and (trusted := self.sources.trusted(a)):
                facts[a.id] = trusted
        holders: dict[str, tuple[Assertion, bool]] = {}
        for a in sorted(facts.values(), key=lambda a: (-a.support, a.relation != next(iter(ask.ends)), a.id)):
            at_object = ask.ends.get(a.relation) == "S"
            here, there = (a.object_id, a.subject_id) if at_object else (a.subject_id, a.object_id)
            if here != anchor or not there or there not in self.entities or a.polarity == "negative" or not _sole(a):
                continue
            if not self.titled(a, ask) or self.rest - terms(f"{a.raw_predicate} {a.role or ''} {a.evidence[0].quote}"):
                continue
            name = terms(self.name(there))
            twin = next((k for k in holders if name <= terms(self.name(k)) or terms(self.name(k)) <= name), None)
            if twin is None or _start(a) > _start(holders[twin][0]):
                holders[twin or there] = (a, at_object)
        if not holders or (len(holders) == 1 and _sole(found)):
            return None
        gone = {k for k, (a, _) in holders.items() if ended(a)}
        for k in holders:
            for a in self.graph.assertions(self.groups, entity_ids={k}, relations={"SUCCEEDED_BY"}):
                if (
                    a.relation == "SUCCEEDED_BY"
                    and a.subject_id == k
                    and a.object_id in holders
                    and a.polarity == "positive"
                    and a.status != "superseded"
                ):
                    gone.add(k)
        current = {k: v for k, v in holders.items() if k not in gone} or holders
        # One position has one holder: whoever took it later replaced the others, when every source gives a date.
        starts = [_start(a) for a, _ in current.values()]
        if all(starts) and len({a.relation for a, _ in current.values()}) == 1 and starts.count(max(starts)) == 1:
            current = {k: v for k, v in current.items() if _start(v[0]) == max(starts)}
        ranked = sorted(
            current.items(), key=lambda kv: (not is_next(kv[1][0]), _negative(_start(kv[1][0])), -kv[1][0].support, kv[0])
        )
        ends = [(k, State(k, steps=((a, at_object),), seen=frozenset({anchor, k}))) for k, (a, at_object) in ranked[:4]]
        return Found(ends, unclear=len(ends) > 1)

    def holds_wanted(self, text: str) -> bool:
        """Does the text name a thing of the kind asked for that the question does not name?"""
        if self.wanted is None:
            return False
        return any(e.type in self.wanted and e.id not in self.q.linked_ids for e in self.named_in(text))

    def _successor(self, end: str, state: State) -> tuple[str, State]:
        """Who holds a title now, when the sources say that its holder handed it over."""
        held = state.steps[-1][0]
        if self.q.tense != "now" or self.q.dated_event or not held.role:
            return end, state
        for a in self.about(end):
            if a.relation == "SUCCEEDED_BY" and a.subject_id == end and a.polarity == "positive" and a.object_id:
                if terms(a.role or "") & terms(held.role) and self._untimely(a) is not None and a.object_id not in state.seen:
                    return a.object_id, replace(state, steps=(*state.steps, (a, False)), seen=state.seen | {a.object_id})
        return end, state

    def name(self, end: str) -> str:
        return self.entities[end].name if end in self.entities else end

    def backwards(self) -> set[tuple[str, str]]:
        """Evidence of the asked relation with the named entity at the end that is asked for: "Who did X buy?" is not
        answered by the sentence that says who bought X."""
        if len(self.asks) != 1 or self.q.expects in ("when", "number"):
            return set()
        ends = self.asks[0].ends
        return {
            (e.chunk_id, e.quote)
            for i in self.q.linked_ids
            for a in self.about(i)
            if a.relation in ends
            and not {a.subject_id, a.object_id} <= self.q.linked_ids
            and ends[a.relation] == ("S" if a.subject_id == i else "O")
            for e in a.evidence
        }

    # ---------- yes or no ----------
    def verdict(self) -> tuple[bool, Assertion] | None:
        """The fact that confirms or denies the relation between two named entities."""
        order = [x.entity.id for x in sorted(self.q.links, key=lambda x: self.q.text.find(x.matched_text))]
        if len(order) < 2 or not self.asks:
            return None
        found = []
        for a in self.about(order[0]):
            ends = self.asks[0].ends.get(a.relation)
            if ends and order[1] in (a.subject_id, a.object_id):
                right = ends == "SO" or (a.object_id if ends == "O" else a.subject_id) == order[1]
                cost = self._untimely(a)
                if right and cost is not None:
                    found.append((cost, -a.confidence, a.id, a))
        if not found:
            return None
        cost, _, _, a = min(found, key=lambda f: f[:3])
        return a.polarity != "negative" and cost < 0.5, a


def _sole(a: Assertion) -> bool:
    return a.role is None or bool(_TOP_ROLE.fullmatch(a.role.strip()))


def _start(a: Assertion) -> str:
    return a.valid_from or ""


def _negative(date: str) -> tuple[int, ...]:
    """Sort key that puts the latest date first and no date last."""
    return tuple(-int(p) for p in date.split("-") if p.isdigit()) or (0,)


def ended(a: Assertion) -> bool:
    return a.status == "superseded" or bool(a.valid_to) or bool(_FORMER.search(f"{a.raw_predicate} {a.role or ''}"))


def is_next(a: Assertion) -> bool:
    return bool(_NEXT.search(f"{a.raw_predicate} {a.role or ''}"))


def _other(end: str) -> str:
    return "S" if end == "O" else "O"
