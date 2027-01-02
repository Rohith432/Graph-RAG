"""What a list question asks for: the kind of item, the relations it has to have, and the other conditions on it."""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from ..ontology import RELATIONS
from .asks import Ask, Span, read_asks, voiced
from .chain import ORGS, PEOPLE, PLACES, THINGS, kinds_of
from .statements import GENERIC
from .text import Question, stem, terms

_COUNT = re.compile(r"\bhow many\b|\b(?:total |overall )?number of\b|\bcount\b", re.I)
_LEAD = r"(?:(?:all|both|the|of|every|each|different|other|various|names?|list|a|us|me|is|are|was|were|do|you|we|have)\s+)*"
_PHRASE = re.compile(
    rf"\b(?:how many|number of|count|which|what|list|name|show|give me|tell me|find|who (?:are|were)|all|every)\s+{_LEAD}"
    r"((?:[\w-]+(?:['’]s)?\s+){0,4}[\w-]+)",
    re.I,
)
_PHRASE_END = re.compile(
    r"\b(?:is|are|was|were|be|been|does|do|did|has|have|had|can|could|will|would|that|which|who|whom|whose|of|at|in|on|by|from|with|for|to|as|and|or"
    r"|there|it|they|we|he|she|the|a|an|mentioned|named|listed|based|located|headquartered|made|owned(?=\s+by)|used|called|under|within|near)\b",
    re.I,
)
# Narrower than chain.kinds_of: "projects" should not list every tool. Roles that no relation stands for come after.
_NARROW: list[tuple[str, frozenset[str] | None]] = [
    (r"projects?|programmes?", frozenset({"PROJECT"})),
    (r"technolog(?:y|ies)|programming languages?", frozenset({"TECHNOLOGY"})),
    (r"products?", frozenset({"PRODUCT"})),
    (r"events?|conferences?|meetings?|workshops?", frozenset({"EVENT"})),
    (r"papers?|books?|publications?|articles?", frozenset({"WORK"})),
    (r"concepts?", frozenset({"CONCEPT"})),
    (r"speakers?|panel+ists?|presenters?|attendees|participants?|guests?|staff|colleagues?|maintainers?|co-?founders?|officers?|experts?"
     r"|representatives?|students?|trustees?|ceos?|chief executives?|bosses|heads?|chairs?|presidents?|doctors?|nurses?|volunteers?|artists?|players?", PEOPLE),
    (r"divisions?|departments?|units?|teams?|societ(?:y|ies)|foundations?|associations?|clubs?|shops?|makers?|contractors?|regulators?|parent compan(?:y|ies)", ORGS),
    (r"customers?|clients?|members?|partners?|owners?|shareholders?|backers?|sponsors?|donors?|organi[sz]ers?", ORGS | PEOPLE),
    (r"sites?|installations?|locations?|plants?|facilit(?:y|ies)|offices?|buildings?|areas?", PLACES | {"PROJECT", "ORGANIZATION"}),
    (r"components?|parts|items?|requirements?|dependenc(?:y|ies)|materials?|features?|versions?|releases?|things", None),
]  # fmt: skip
# Words that hold a list question together and say nothing about which items are wanted.
FILLER = terms(
    "wholly fully mentioned named listed listing appear appears found there total altogether exist documents files corpus different other count number "
    "list names far yet already currently only including include included full complete altogether known so get gets together ever years during until itself themselves end start beginning same still"
)
_EXTREME = re.compile(
    r"\b(?:most|least|largest|biggest|smallest|highest|lowest|oldest|newest|latest|earliest|longest|shortest|best|worst|first|last|top|average|more often)\b",
    re.I,
)
_NEGATIVE = re.compile(r"\b(?:not|never|no longer|without|except|neither|besides|apart from|other than)\b|n['’]t\b", re.I)
_HISTORY = re.compile(
    r"\bha(?:s|ve)\s+(?-i:[A-Z]).{1,60}?\s(?:\w+ed|held|led|run|made|built|written|been|sold|bought|won|taught)\b|\bover the (?:years|time)|\bso far\b|\bever\b|\bthroughout\b|\bin (?:its|their) history\b|\bsuccessive\b|\bwho (?:has|have) been\b|\bha(?:s|ve|d)\s.{2,60}\bhad\b",
    re.I,
)
_SINCE = re.compile(
    r"\b(since|after|from|before|until|by|between)\s+(?:the\s+)?(?:(?:start|end|beginning) of\s+)?(?:\d{1,2}\s+)?(?:[A-Z][a-z]+\s+)?((?:1[5-9]|20)\d\d)"
    r"(?:\s+(?:and|to)\s+(?:\d{1,2}\s+)?(?:[A-Z][a-z]+\s+)?((?:1[5-9]|20)\d\d))?",
)
_HAVE = re.compile(r"\b(?:have|has|had|includes?|contains?|comprises?)\b", re.I)
_IN = re.compile(r"\b(?:in|at|from|near|around)\s+(?:the\s+)?$", re.I)
_OF = re.compile(r"\b(?:of|by|from)\s+(?:the\s+)?$", re.I)
_POINTING = re.compile(
    r"\b(?:it|its|they|their|them|he|she|his|him|her)\b|\b(?:that|this|those|these|the same) (?!(?:is|are|was|were|has|have|had|can|do|does|did)\b)\w+\s*(?:\?|$|[a-z]+\s*\?)",
    re.I,
)
PLACED = {"HEADQUARTERED_IN": "S", "LOCATED_IN": "S"}
VERBAL = "OTHER"  # a verb the ontology has no relation for is compared with the words of the fact


@dataclass(frozen=True)
class Condition:
    """The item stands in the relation of `ask` to one of `anchors`, or to anything that meets `inner`."""

    ask: Ask
    anchors: frozenset[str] = frozenset()
    inner: Condition | None = None
    kinds: frozenset[str] | None = None  # of the thing in between, when there is an `inner`


@dataclass(frozen=True)
class ListQuery:
    count: bool
    noun: str  # "founding members"
    head: str  # "members"
    kinds: frozenset[str] | None
    conditions: tuple[Condition, ...] = ()
    words: frozenset[str] = frozenset()  # other content words that the sources have to say
    asked: frozenset[str] = frozenset()  # the words of the relations
    pairs: tuple[str, ...] = ()  # its content words that stand side by side: "control room"
    names: tuple[frozenset[str], ...] = ()  # for each name in the question its squashed spellings
    period: tuple[str, str] | None = None  # first and last year that fit
    years: frozenset[str] = frozenset()  # other years in the question: "the 2024 summit"
    history: bool = False  # every holder there ever was
    at: str | None = None  # "as of 2024"
    special: bool = False  # the head is a narrower kind than any entity type
    exact: bool = True  # False: a name or a second condition could not be placed, so that only lists in a text can answer


def over_time(question: str) -> bool:
    """Every holder there ever was, not only the present one."""
    return bool(_HISTORY.search(question))


_SEVERAL = re.compile(
    r"\bwho (?:all )?(?:was|were|is|are) (?:present|there|on|at|in(?! charge)|among)\b|^\W*what (?:has|have|does|did) |\bwhat (?:software|hardware|equipment) |\bwho (?:attended|joined|spoke|participated|took part)\b",
    re.I,
)


def may_list(question: str) -> bool:
    """Wording that fits one thing as well as several."""
    return bool(_SEVERAL.search(question)) or counts(question)


# Kinds that are narrower than an entity type: a company that somebody owns is no hospital unless a text says so.
_SPECIAL = re.compile(
    r"(?:hospital|clinic|universit|college|school|bank|museum|librar|charit|airline|hotel|restaurant|farm|port|cit|countr|island|engineer|scientist|doctor"
    r"|nurse|teacher|artist|architect|lawyer|author|robot|database|language|book|paper|film|vessel|ship|aircraft|vaccine|drug|medicine)(?:s|y|ies)",
    re.I,
)


def counts(question: str) -> bool:
    return bool(_COUNT.search(question))


def item_kinds(phrase: str) -> frozenset[str] | None:
    for pattern, kinds in _NARROW:
        if re.search(rf"\b(?:{pattern})$", phrase, re.I):
            return kinds
    last = phrase.split()[-1:] or [""]
    return kinds_of(last[0]) or kinds_of(phrase)


def _phrase(text: str, names: list[Span], stops: list[int]) -> tuple[str, int]:
    """The noun phrase that names the items and where it ends."""
    for m in _PHRASE.finditer(text):
        start = m.start(1)
        inside = next((s for s in names if s[0] <= start < s[1]), None)
        if inside:  # "What are Acme's products?", "Which Acme products ..."
            start = inside[1] + len((re.match(r"(?:['’]s?)?\s*", text[inside[1] :]) or [""])[0])
        stop = min((s for s in [*(s[0] for s in names), *stops] if s >= start), default=len(text))
        cut = _PHRASE_END.search(text, start, max(start, min(m.end(1) + (30 if inside else 0), stop)))
        end = cut.start() if cut else min(m.end(1) + (30 if inside else 0), stop)
        phrase = re.match(r"[\w\s'’-]*", text[start:end])[0]  # type: ignore[index]
        words = phrase.split()
        while words and words[-1].lower().endswith("ly"):
            words.pop()
        # "components fail": what follows a plural that names a kind, and names none itself, is a verb.
        last = max((n for n, w in enumerate(words) if w.endswith("s") and item_kinds(w)), default=len(words) - 1)
        if words and not item_kinds(words[-1]) and last < len(words) - 1:
            return " ".join(words[: last + 1]), start + text[start:].find(words[last]) + len(words[last])
        if words:
            return " ".join(words[:5]), start + len(phrase.rstrip())
    return "", 0


def read_list_query(q: Question, spans: list[Span]) -> ListQuery | None:
    """None when the question holds something that this way of answering would get wrong, such as "the largest" or "not"."""
    text = q.text
    if re.search(r"\W[A-Z]", text):  # "room" is a word where names are written with a capital, even if something is called Room
        plain = {text[slice(*s)] for s in spans if text[slice(*s)].islower()}
        q = replace(
            q, links=tuple(x for x in q.links if x.matched_text not in plain), names=tuple(n for n in q.names if n not in plain)
        )
        q = replace(q, attributes=q.attributes | {t for p in plain for t in terms(p)})
        spans = [s for s in spans if text[slice(*s)] not in plain]
    numbers = {text[slice(*s)] for s in spans if text[slice(*s)].isdigit()}  # "meeting 7"
    q = replace(q, names=tuple(n for n in q.names if n not in numbers), attributes=q.attributes | numbers)
    spans = [s for s in spans if text[slice(*s)] not in numbers]
    if _EXTREME.search(text) or _NEGATIVE.search(text):
        return None
    if not q.links and not q.names and _POINTING.search(text):
        return None  # "that company" in a question without a name: everybody's staff is not its staff
    people = bool(re.match(r"\W*(?:\w+\W+){0,3}who\b", text, re.I))
    open_ended = people or bool(re.match(r"\W*what\s+(?:has|have|had|did|does|do|is|are)\b", text, re.I))
    asks = _merged(read_asks(text, spans, False), text)
    noun, noun_end = _phrase(text, spans, [a.start for a in asks if a.kind != "noun"])
    if not noun and not open_ended:
        return None
    head = (noun.split() or [""])[-1]
    kinds = item_kinds(noun) if noun else None
    by_span = {
        s: frozenset(x.entity.id for x in q.links if x.matched_text.casefold() == text[slice(*s)].casefold()) for s in spans
    }
    placed = sorted((s, ids) for s, ids in by_span.items() if ids)
    if not asks and placed:
        asks = _unlisted_verb(q, text, spans, noun_end)
    conditions, exact = _conditions(text, asks, placed, q)
    conditions += _implied(text, placed, conditions, q, head, kinds)
    used = frozenset().union(*(a for c in conditions for a in _anchors(c)))
    if any(not ids & used for _, ids in placed):
        exact = False
    firm = {t for x in q.links for t in terms(x.matched_text)}
    exact &= all(terms(n) <= firm for n in q.names)
    if people and not noun and conditions:
        kinds = (_far_side(conditions[0].ask) or PEOPLE) & (PEOPLE | ORGS) or PEOPLE
    elif people and not noun:
        kinds = PEOPLE
    elif not noun and conditions:
        kinds = _far_side(conditions[0].ask)
    # "software products": a word that is a kind itself widens the kind, and no text has to say it.
    wider = [
        w for w in noun.split()[:-1] if re.fullmatch(r"software|hardware|technology|tools?|systems?|digital|online", w, re.I)
    ]
    if wider and kinds:
        kinds |= THINGS
    asked = frozenset(t for a in asks for t in terms(a.words))
    period = _period(q)
    purpose = re.search(r"\bfor (?:their|its|his|her)\b.*", text)
    aside = terms(" ".join([*wider, purpose[0] if purpose else ""]))
    if asked & terms("attended attendees participants present"):
        aside |= terms("meeting event session")
    words = frozenset(
        t for t in q.attributes | terms(noun)
        if t not in asked | aside and (t not in FILLER or t == "found" and not re.search(r"\bfound\b", text, re.I)) and t != stem(head) and not re.fullmatch(r"(?:1[5-9]|20)\d\d", t)
    )  # fmt: skip
    outside = "".join(c for i, c in enumerate(text) if not any(a <= i < b for a, b in spans))
    years = (
        frozenset(re.findall(r"\b(?:1[5-9]|20)\d\d\b", outside))
        - frozenset(period or ())
        - frozenset(y for m in _SINCE.finditer(text) for y in m.groups()[1:] if y)
    )
    forms = []
    for name in dict.fromkeys(text[slice(*s)] for s in spans):
        known = {f for x in q.links if x.matched_text.casefold() == name.casefold() for f in (x.entity.name, *x.entity.aliases)}
        forms.append(frozenset({name, *known}))
    return ListQuery(
        count=counts(text), noun=noun, head=head, kinds=kinds, conditions=tuple(conditions), words=words, asked=asked,
        pairs=tuple(m[1] for m in re.finditer(r"(?=\b([a-z][\w-]{2,} [a-z][\w-]{2,}))\b", outside) if len(terms(m[1])) == 2), names=tuple(forms), period=period, years=years, at=q.at, special=bool(_SPECIAL.fullmatch(head)), history=over_time(text), exact=exact,
    )  # fmt: skip


def _far_side(ask: Ask) -> frozenset[str] | None:
    """The kinds of thing that can stand where the unknown is."""
    sides = [(RELATIONS[r].source if e == "S" else RELATIONS[r].target) for r, e in ask.ends.items() if r != VERBAL]
    return frozenset().union(*sides) or None


def _anchors(c: Condition) -> list[frozenset[str]]:
    return [c.anchors, *(_anchors(c.inner) if c.inner else [])]


def _merged(asks: list[Ask], text: str) -> list[Ask]:
    """ "wholly owned subsidiaries" and "which subsidiaries does X own" ask for one relation in two words."""
    out: list[Ask] = []
    for a in asks:
        twin = next((b for b in out if set(b.ends) & set(a.ends) and not kinds_of(text[b.end : a.start])), None)
        if twin is None:
            out.append(a)
            continue
        if a.kind == "noun" and not text[twin.end : a.start].strip():  # "owned subsidiaries": the noun says which end is meant
            out[out.index(twin)] = replace(a, words=f"{twin.words} {a.words}")
            continue
        both = {r: a.ends[r] for r in a.ends if r in twin.ends and a.ends[r] == twin.ends[r]}
        loose = [x for x in (twin, a) if "SO" in x.ends.values()]
        if both or loose:
            best = (a if loose and loose[0] is twin else twin) if loose else twin
            kind = "noun" if "noun" in (twin.kind, a.kind) else best.kind
            out[out.index(twin)] = replace(
                best,
                kind=kind,
                words=f"{twin.words} {a.words}",
                start=twin.start,
                end=max(twin.end, a.end) if loose else best.end,
            )
        else:
            out.append(a)
    return out


def _unlisted_verb(q: Question, text: str, spans: list[Span], after: int) -> list[Ask]:
    """ "Which sites does X operate?": the word that the ontology does not know, as the relation itself."""
    for m in re.finditer(r"[a-z]{4,}", text[after:]):
        start, end = after + m.start(), after + m.end()
        led = re.search(r"(?:^|\b(?:who|that|which|is|are|was|were|been|has|have|had)\s+)(?:\w+ly\s+)?$", text[:start], re.I)
        done = re.search(r"\b(?:did|does|do|has|have|had)\b", text, re.I) and any(e <= start <= e + 1 for _, e in spans)
        follows = re.match(r"\s*(?:(?:by|in|for|with|to|at|on|from)\s+)?(?:the\s+)?", text[end:])
        object_next = any(s == end + follows.end() for s, _ in spans) if follows else False
        if not done and not object_next or not led and start - after > 1 and not done:
            continue  # a noun with an article or a preposition, not what the items do
        if any(s <= start < e for s, e in spans) or not terms(m.group()) - FILLER - GENERIC:
            continue
        return [Ask(start, end, m.group(), voiced(text, start, end, {VERBAL: "S"}, spans))]
    return []


def _conditions(
    text: str, asks: list[Ask], placed: list[tuple[Span, frozenset[str]]], q: Question
) -> tuple[list[Condition], bool]:
    """Each relation with the name beside it. A relation followed by "the companies that ..." rests on the next relation."""
    out: list[Condition] = []
    taken: set[Span] = set()
    exact = True
    pending: list[tuple[Ask, frozenset[str] | None]] = []
    for n, ask in enumerate(asks):
        limit = asks[n + 1].start if n + 1 < len(asks) else len(text)
        after = [(s, ids) for s, ids in placed if ask.end <= s[0] < limit and s not in taken]
        before = [(s, ids) for s, ids in placed if s[1] <= ask.start and s not in taken and (n == 0 or s[0] >= asks[n - 1].end)]
        if not after and not before and n + 1 == len(asks):
            before = [(s, ids) for s, ids in placed if s[1] <= ask.start and s not in taken]
        between = text[ask.end : limit]
        joint = re.search(
            r"\b(?:the|a|an|any|all|every|which|what)?\s*([a-z][\w-]*)\s*(?:that|which|who|whose)?\s*(?:is|are|was|were)?\s*$",
            between,
        )
        inner_kinds = kinds_of(between) if n + 1 < len(asks) else None
        noun_next = (
            n + 1 < len(asks)
            and bool(re.search(r"\b(?:the|a|an|any)\s+$", between))
            and re.search(r"(?:r|rs|ry|ries|nt|nts)$", asks[n + 1].words)
        )
        if not after and not before and n + 1 < len(asks) and joint and (inner_kinds or noun_next):
            pending.append((ask, inner_kinds))
            continue
        spot = (after or before[::-1] or [None])[0]
        if spot is None:
            exact &= n == 0 and len(asks) == 1 and not placed
            condition = Condition(ask)
        else:
            taken.add(spot[0])
            types = {x.entity.type for x in q.links if x.entity.id in spot[1]}
            if (
                set(ask.ends) <= set(PLACED) and types & PLACES
            ):  # "have their head office in X": the place is known, not its tenant
                ask = replace(ask, ends=dict.fromkeys(ask.ends, "S"))
            condition = Condition(ask, spot[1])
        while pending:
            outer, kinds = pending.pop()
            condition = Condition(outer, inner=condition, kinds=kinds)
        out.append(condition)
    return out, exact


def _implied(
    text: str,
    placed: list[tuple[Span, frozenset[str]]],
    conditions: list[Condition],
    q: Question,
    head: str,
    kinds: frozenset[str] | None,
) -> list[Condition]:
    """Relations that only a preposition or "have" stands for: "companies in Oslo", "departments does X have", "X's products"."""
    used = frozenset().union(*(a for c in conditions for a in _anchors(c)))
    types = {x.entity.id: x.entity.type for x in q.links}
    out = []
    for span, ids in placed:
        if ids & used:
            continue
        here = {types[i] for i in ids}
        ends = None
        if here & PLACES and (_IN.search(text[: span[0]]) or not conditions and here <= PLACES):
            ends = PLACED
            ids = frozenset(i for i in ids if types[i] in PLACES)
        elif conditions or not kinds:
            continue
        elif (
            kinds & {"PRODUCT"}
            and not here <= THINGS
            and (text[span[1] :][:2] in ("'s", "’s", "' ", "’ ") or _OF.search(text[: span[0]]) or _HAVE.search(text))
        ):
            ends = {"DEVELOPS": "O"}
        elif _HAVE.search(text):
            ends = {"PART_OF": "S"}
        if ends:
            out.append(Condition(Ask(*span, "", dict(ends)), ids))
    return out


def _period(q: Question) -> tuple[str, str] | None:
    m = _SINCE.search(q.text)
    if m:
        word, first, last = m.group(1).lower(), m.group(2), m.group(3)
        if last:
            return first, last
        if word in ("since", "from"):
            return first, "9999"
        if word == "after":
            return str(int(first) + 1), "9999"
        return "0000", str(int(first) - (word == "before"))
    return (q.at[:4], q.at[:4]) if q.at and q.dated_event else None
