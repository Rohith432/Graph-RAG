"""Which relations a question asks for, which end of each relation is the unknown, and in which order they nest."""

from __future__ import annotations

import re
from dataclasses import dataclass

from .text import akin_to, terms

# "S" and "O" are the two ends of a relation as the ontology stores it.
# Nouns name one end: the founder is the subject of FOUNDED. (pattern, relation -> end that the noun names)
_NOUNS: list[tuple[str, dict[str, str]]] = [
    (r"chief executives?(?: officers?)?|ceos?|boss(?:es)?", {"HAS_CEO": "O", "LEADS": "S", "WORKS_FOR": "S"}),
    (r"(?:(?:executive|managing|general|team|project) )?(?:directors?(?:[- ]general)?|heads?|managers?|leaders?|chair(?:man|woman|person)?|presidents?)",
     {"LEADS": "S", "HAS_CEO": "O", "WORKS_FOR": "S"}),
    (r"(?:lead )?(?:maintainers?|developers?)|lead(?= (?:of|on|for)\b)", {"LEADS": "S", "DEVELOPS": "S", "WORKS_FOR": "S"}),
    (r"(?:co-?)?founders?", {"FOUNDED": "S"}),
    (r"owners?|parent(?: (?:company|firm|group|organi[sz]ation))?|holding company", {"SUBSIDIARY_OF": "O", "ACQUIRED": "S"}),
    (r"subsidiar(?:y|ies)", {"SUBSIDIARY_OF": "S", "ACQUIRED": "O"}),
    (r"makers?|manufacturers?|creators?|vendors?|builders?", {"DEVELOPS": "S"}),
    (r"authors?|writers?", {"AUTHORED": "S"}),
    (r"employers?", {"WORKS_FOR": "O", "LEADS": "O", "HAS_CEO": "S"}),
    (r"members?", {"MEMBER_OF": "S"}),
    (r"successors?|replacement", {"SUCCEEDED_BY": "O"}),
    (r"predecessors?", {"SUCCEEDED_BY": "S"}),
    (r"headquarters|head offices?|hq", {"HEADQUARTERED_IN": "O", "LOCATED_IN": "O"}),
    (r"birthplace|home ?town", {"BORN_IN": "O"}),
    (r"rivals?|competitors?", {"COMPETES_WITH": "SO"}),
    (r"partners?", {"PARTNERS_WITH": "SO"}),
    (r"divisions?|departments?|branch(?:es)?", {"PART_OF": "S"}),
    (r"customers?|clients?", {"OTHER": "S"}),
    (r"operators?", {"OTHER": "S"}),
    (r"suppliers?", {"OTHER": "S", "DEVELOPS": "S"}),
    (r"shareholders?|investors?|backers?", {"OTHER": "S"}),
]  # fmt: skip
# Verbs: relation -> end of the doer in an active sentence ("X owns Y": X is the object of SUBSIDIARY_OF).
_VERBS: list[tuple[str, dict[str, str]]] = [
    (r"(?:holds?|held|has|had|have|owns?|owned|bought|took|taken) (?:\w+ )?(?:shares?|stakes?|interests?)(?: in)?|invest(?:s|ed)? in|back(?:s|ed)",
     {"OTHER": "S"}),
    (r"ma(?:ke|kes|de) up", {"PART_OF": "S"}),
    (r"behind", {"DEVELOPS": "S"}),  # "the company behind X"
    (r"operates?|operated|suppl(?:y|ies|ied)", {"OTHER": "S"}),
    (r"built into", {"PART_OF": "S", "USES": "O", "DEPENDS_ON": "O"}),
    (r"built on(?: top of)?|depends? (?:up)?on|depended on|rel(?:y|ies|ied) on|requires?|required|needs?|needed",
     {"DEPENDS_ON": "S", "USES": "S"}),
    (r"runs? on|running on|uses?|used|using", {"USES": "S", "DEPENDS_ON": "S"}),
    (r"runs|run", {"LEADS": "S", "HAS_CEO": "O", "USES": "S"}),
    (r"leads?|led|headed|heads(?= (?:the )?[A-Z])|manages?|managed|directs?|directed|chairs|chaired|oversees?|oversaw|(?:is|are|was|were|been) in charge of",
     {"LEADS": "S", "HAS_CEO": "O"}),
    (r"(?:co-?)?founded|(?:co-?)?found|established|set up|started|created", {"FOUNDED": "S", "DEVELOPS": "S"}),
    (r"took over from|take over from|takes over from|succeed(?:s|ed)?|followed|replaced?|replaces", {"SUCCEEDED_BY": "O"}),
    (r"took over|taken over", {"ACQUIRED": "S", "SUBSIDIARY_OF": "O", "SUCCEEDED_BY": "O"}),
    (r"acquired?|acquires|bought|buys?|purchased?|purchases", {"ACQUIRED": "S", "SUBSIDIARY_OF": "O"}),
    (r"owns?|owned", {"SUBSIDIARY_OF": "O", "ACQUIRED": "S"}),
    (r"belongs? to|belonged to|belong", {"SUBSIDIARY_OF": "S", "PART_OF": "S", "MEMBER_OF": "S"}),
    (r"develops?|developed|makes?|made|builds?|built|maintains?|maintained|produces?|produced|designed|designs|manufactures?|manufactured|invented",
     {"DEVELOPS": "S"}),
    (r"sells?|sold|selling|offers?|offered|offering", {"DEVELOPS": "S"}),
    (r"wrote|writes?|written|authored|published", {"AUTHORED": "S", "DEVELOPS": "S"}),
    (r"works? on|worked on|working on", {"DEVELOPS": "S", "LEADS": "S", "PARTICIPATED_IN": "S"}),
    (r"works?(?: (?:for|at))?|worked(?: (?:for|at))?|working (?:for|at)", {"WORKS_FOR": "S", "LEADS": "S", "HAS_CEO": "O"}),
    (r"employs?|employed|hired?|hires", {"WORKS_FOR": "O", "LEADS": "O", "HAS_CEO": "S"}),
    (r"joined?|joins", {"MEMBER_OF": "S", "WORKS_FOR": "S"}),
    (r"took part in|takes? part in|participated?(?: in)?|attended?", {"PARTICIPATED_IN": "S"}),
    (r"competes?(?: with)?|competed(?: with)?", {"COMPETES_WITH": "SO"}),
    (r"partners with|partnered(?: with)?|collaborates?(?: with)?|collaborated(?: with)?", {"PARTNERS_WITH": "SO"}),
    (r"(?:is|are|was|were) part of", {"PART_OF": "S"}),
]  # fmt: skip
# The subject is always the thing that is somewhere; the place is the other end.
_PLACED: list[tuple[str, dict[str, str]]] = [
    (r"based|headquartered|located|situated", {"HEADQUARTERED_IN": "S", "LOCATED_IN": "S"}),
    (r"born", {"BORN_IN": "S"}),
]
_ALL = [
    (kind, re.compile(rf"\b(?:{pattern})\b", re.I), ends)
    for kind, table in (("noun", _NOUNS), ("verb", _VERBS), ("placed", _PLACED))
    for pattern, ends in table
]
_DATED = {"FOUNDED": "FOUNDED_ON", "BORN_IN": "BORN_ON"}
_OPENER = re.compile(r"\b(?:that|which|who|whom|whose|what|did|do|does|has|have|had|where|when)\b", re.I)
_OTHER_END = {"S": "O", "O": "S", "SO": "SO"}
Span = tuple[int, int]
# Words for relations that the ontology does not have: a question in one wording finds a fact in another.
_FAMILIES = [
    re.compile(rf"\b(?:{p})\b", re.I)
    for p in (
        r"(?:share|stake|interest|slice)(?:s|holders?|holding)?|(?:minority |majority )?shareholders?|invest\w*|back(?:s|ed|ers?)",
        r"customers?|clients?",
        r"operat\w+|runs?|ran",
        r"suppl\w+|deliver\w*|provid\w+",
        r"fund\w*|grants?|financ\w+|sponsor\w*",
        r"organi[sz]\w+|host\w*",
    )
]


@dataclass(frozen=True)
class Ask:
    start: int
    end: int
    words: str
    ends: dict[str, str]  # relation -> ends ("S", "O" or "SO") at which the unknown may sit
    kind: str = "verb"  # "noun", "verb" or "placed"
    trailing: bool = False  # "Where is ... based?": said last, yet about the whole phrase before it


def read_asks(text: str, names: list[Span], dated: bool) -> list[Ask]:
    """Relation words outside the names, in text order. `dated`: the question wants a date."""
    found = [
        (m.start(), m.end(), kind, ends)
        for kind, pattern, ends in _ALL
        for m in pattern.finditer(text)
        if not any(m.start() < e and s < m.end() for s, e in names)
        and not (kind == "verb" and re.search(r"\bto\s+$", text[: m.start()]))  # "needed in order to run"
    ]
    kept: list[tuple[int, int, str, dict[str, str]]] = []
    for f in sorted(found, key=lambda f: (f[0], f[0] - f[1])):
        if not kept or f[0] >= kept[-1][1]:
            kept.append(f)
    out = []
    for i, (start, end, kind, ends) in enumerate(kept):
        trailing = kind == "placed" and not re.match(r"\s+(?:in|at|near)\s+\S", text[end:])
        if kind == "verb":
            ends = voiced(text, start, end, ends, names)
        elif trailing:
            ends = {r: "O" for r in ends}
        if dated and i in (0, len(kept) - 1):
            ends = {_DATED.get(r, r): "O" if r in _DATED else e for r, e in ends.items()}
        out.append(Ask(start, end, text[start:end], ends, kind, trailing))
    return out


def voiced(text: str, start: int, end: int, doer: dict[str, str], names: list[Span]) -> dict[str, str]:
    """Turn 'end of the doer' into 'end of the unknown', from voice and word order; both ends when that is unclear."""
    before, after = text[:start], text[end:]
    done_to = {r: _OTHER_END[e] for r, e in doer.items()}
    if re.match(r"\s+by\b", after):  # "who was X acquired by?" or "the firm acquired by X"
        return done_to if re.match(r"\s+by\s+\w", after) else doer
    if re.search(r"\b(?:was|were|been|being)\s+(?:\w+ly\s+)?$", before, re.I):  # "the company that was acquired"
        return doer
    opener = ([m for m in _OPENER.finditer(before)] or [None])[-1]
    word, at = (opener.group().lower(), opener.end()) if opener else ("", 0)
    gap = before[at:]
    if word in ("did", "do", "does") or (word in ("has", "have", "had") and gap.strip()):  # "which firm did X buy"
        return done_to
    inside = [s for s, e in names if at <= s and e <= start]
    if inside:
        # "when was X bought"; "the tool (that) X uses"; but in "Which X uses ..." the name is part of the unknown.
        passive = re.search(r"\b(?:was|were)\s+(?:the\s+)?$", text[: inside[0]], re.I)
        return doer if passive or (word == "which" and not before[: at - len(word)].strip()) else done_to
    return doer if re.match(r"\s+\S", after) else {r: "SO" for r in doer}


def same_matter(asked: str, said: str) -> bool:
    """Do the words of an unclassified fact mean what the question asks?"""
    return any(f.search(asked) and f.search(said) for f in _FAMILIES) or any(akin_to(t, terms(said)) for t in terms(asked))


def doer_ends(sentence: str, item: Span, ends: dict[str, str], words: str) -> bool:
    """Do the words at `item` stand, in a statement, at the end of the relation that `ends` asks for? A noun such as "partners" has
    no sides; "A bought B" and "B was bought by A" do."""
    for pattern, doer in _VERBS:
        shared = [r for r in ends if r in doer]
        m = next((m for m in re.finditer(rf"\b(?:{pattern})\b", sentence) if m.end() <= item[0] or m.start() >= item[1]), None)
        if not shared or m is None:
            continue
        r = shared[0]
        if "SO" in (ends[r], doer[r]):
            return True
        passive = re.search(r"\b(?:is|are|was|were|been|being)\s+(?:\w+ly\s+)?$", sentence[: m.start()]) or re.match(
            r"(?:\s+\w+){0,4}\s+by\b", sentence[m.end() :]
        )
        return (item[1] <= m.start()) == ((ends[r] == doer[r]) != bool(passive))
    for m in re.finditer(r"\b[a-z]{4,}\b", sentence) if "OTHER" in ends else ():  # the very verb of the question
        if akin_to(m.group(), terms(words)) and (m.end() <= item[0] or m.start() >= item[1]):
            passive = re.match(r"(?:\s+\w+){0,2}\s+by\b", sentence[m.end() :])
            return ends["OTHER"] == "SO" or (item[1] <= m.start()) == ((ends["OTHER"] == "S") != bool(passive))
    nouns = [pattern for pattern, named in _NOUNS if set(named) & set(ends)]
    return any(re.search(rf"\b(?:{p})\b", sentence, re.I) for p in nouns)


def nesting(asks: list[Ask], text: str, anchor: Span) -> list[int]:
    """Indexes of the asks from the one next to the anchor outwards, as English nests them."""
    before = [i for i, a in enumerate(asks) if a.end <= anchor[0]][::-1]
    after = [i for i, a in enumerate(asks) if a.start >= anchor[1] and not a.trailing]
    last = [i for i, a in enumerate(asks) if a.start >= anchor[1] and a.trailing]
    if re.match(r"['’]s?\b", text[anchor[1] :]):  # "X's owner's founder"
        return after + before + last
    if after and before:
        # "the tool that X uses": a noun phrase, not a preposition or the ask itself, stands before the name.
        close = len(text[anchor[1] : asks[after[0]].start].split()) <= 3
        between = text[asks[before[0]].end : anchor[0]]
        joined = re.search(r"\b(?:of|by|with|for|from|at|in|on|to)\s+(?:the\s+)?$", between)
        if close and not joined and len(re.sub(r"\bthe\b", "", between).split()) >= 1:
            return [after[0], *before, *after[1:], *last]
    return before + after + last
