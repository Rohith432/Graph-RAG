"""Small text tools: sentences with exact spans, question terms, named things and the expected kind of answer."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from ..models import LinkedEntity
from ..retrieval.text import stem
from .statements import GENERIC, intents_of

STOP = frozenset(
    "a an the and or but if of in on at to from by for with about into over after before between during through as is are was were "
    "be been being am do does did done has have had having will would can could should may might must shall not no nor so than then "
    "that this these those there here it its they them their he him his she her hers we us our you your i me my who whom whose which "
    "what when where why how many much any some all each every other another such same own also only just very more most both "
    "please tell give list explain describe show me name say says said according document documents text source sources".split()
)
# Verbs that open a request with a capital: "Compare Acme and Zeta" names two things, not "Compare Acme".
_REQUESTS = frozenset("compare contrast summarise summarize outline find count".split())
_ABBREVIATION = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|Prof|Inc|Ltd|Co|Corp|No|St|vs|etc|approx|e\.g|i\.e)|\b[A-Z])\.$")
_BREAK = re.compile(r"(?<=[.!?])[\"')\]”’]*\s+(?=[\"'(\[“‘]?[A-Z0-9])|\n\s*\n|\n(?=\s*(?:[-*•|#]|\d+[.)]\s))")
DATE = re.compile(
    r"\b(?:1[5-9]|20)\d\d\b|\b(?:Jan|Feb|Mar|Apr|May|June?|July?|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.? \d{1,2}\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b"
)
DAY = re.compile(
    r"\b(?:\d{1,2} )?(?:January|February|March|April|May|June|July|August|September|October|November|December)(?: \d{1,2},)? (?:1[5-9]|20)\d\d\b"
    r"|\b(?:1[5-9]|20)\d\d(?:-\d\d){0,2}\b"
)
_NUMBER_WORDS = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million billion dozen"
NUMBER = re.compile(r"\d|\b(?:" + _NUMBER_WORDS.replace(" ", "|") + r")\b", re.I)
# A number and the words after it: "two former subsidiaries", but not "2024 subsidiaries".
NUMBER_PHRASE = re.compile(
    r"\b(?!(?:1[5-9]|20)\d\d\b)(?:\d{1,3}(?:[,.]\d{3})+|\d+|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozens?|hundreds?"
    r"|thousands?)\b((?:\s+[\w-]+){1,3})",
    re.I,
)
_HABIT = re.compile(r"\bwhen (?:is|are|do|does)\b|\b(?:what|which) (?:days?|months?) (?:is|are|do|does)\b", re.I)
TIMING = re.compile(
    r"\b(?:Jan|Febr)uary\b|\b(?:March|April|May|June|July|August|September|October|November|December)\b"
    r"|\b(?i:spring|summer|autumn|winter|monsoon|(?:mon|tues|wednes|thurs|fri|satur|sun)days?|weekends?|daily|weekly|monthly|yearly|annually"
    r"|midnight|noon|midday|dawn|dusk|sunrise|sunset|morning|afternoon|evening|night"
    r"|when|once|as soon as|after|before|until|at the end of|at the start of|every|(?:next|following|same|each) (?:day|week|month|year)|\d{1,2}(?:st|nd|rd|th))\b"
    r"|\b\d{1,2}(?:[:.]\d\d| ?[ap]\.?m\b)|\b\d+ (?:minutes|hours|days|weeks|months|years)\b"
)
_PLACE = re.compile(r"\b(?:in|at|near|from|to|into|of)\s+(?:the\s+)?[A-Z]")
_NAME = re.compile(r"(?:[A-Z][\w&.'-]*|[A-Za-z]*\d[\w.-]*)(?:\s+(?:(?:of|de|van|von)\s+)?(?:[A-Z][\w&.'-]*|\d[\w.-]*))*")


def sentences(text: str, kind: str = "text") -> list[str]:
    """Verbatim, whitespace-trimmed pieces of text, in order."""
    out, start = [], 0
    breaks = re.finditer(r"\n", text) if kind in ("table", "code", "list") else _BREAK.finditer(text)
    for m in breaks:
        if kind not in ("table", "code", "list") and _ABBREVIATION.search(text[start : m.start()]):
            continue
        out.append(text[start : m.start()] + m.group().rstrip())
        start = m.end()
    out.append(text[start:])
    return [s for s in (s.strip() for s in out) if s]


def terms(text: str) -> set[str]:
    return {
        stem(w)
        for w in re.findall(r"\w+(?:['’]s)?", text)
        if w.lower().removesuffix("'s") not in STOP and (len(w) > 1 or w.isdigit())
    }


_IRREGULAR = dict(
    pair.split("=")
    for pair in "mad=mak built=build held=hold led=lead bought=buy sold=sell wrot=writ written=writ ran=run gav=giv taught=teach won=win".split()
)


def akin(a: str, b: str) -> bool:
    """One word family: "operate" and "operator", "planned" and "plan", but not "contract" and "control"."""
    a, b = _IRREGULAR.get(a, a), _IRREGULAR.get(b, b)
    if a == b:
        return True
    n = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
    return n >= 4 and n >= 0.72 * max(len(a), len(b))


def akin_to(word: str, words: set[str] | frozenset[str]) -> bool:
    return stem(word) in words or any(akin(stem(word), w) for w in words)


def squash(text: str) -> str:
    """Lower-case words separated by single spaces, for containment tests on whole words."""
    return " " + " ".join(re.findall(r"\w+", re.sub(r"['’]s\b", "", text.lower()))) + " "


name_form = lru_cache(maxsize=65536)(squash)  # the names of a whole corpus are needed for every question


@dataclass(frozen=True)
class Question:
    text: str
    expects: str | None  # "who" | "when" | "where" | "number"
    names: tuple[str, ...]  # specific named things that the evidence has to contain
    attributes: frozenset[str]  # content terms that are not part of a name
    intents: frozenset[str] = field(default_factory=frozenset)  # relations the wording asks about
    linked_ids: frozenset[str] = field(default_factory=frozenset)
    links: tuple[LinkedEntity, ...] = ()
    at: str | None = None  # the time asked about: "2024" or "2024-03"
    tense: str | None = None  # "now", "past" (asks for a former state) or None when the wording fits both
    dated_event: bool = False  # "in 2024" rather than "since 2024" or "as of 2024"

    @property
    def forms(self) -> set[str]:
        """Every known spelling of the things the question names, squashed."""
        known = {f for x in self.links for f in (x.matched_text, x.entity.name, *x.entity.aliases)}
        return {f for f in map(squash, {*self.names, *known}) if f.strip()}


def foreign_names(sentence: str, forms: set[str]) -> bool:
    """Does the sentence name something of two or more words that the question does not?"""
    return any(
        len(m.group().split()) > 1 and not re.search(r"\d", m.group()) and not any(f.strip() in squash(m.group()) for f in forms)
        for m in _NAME.finditer(sentence)
    )


_MONTHS = {m: f"{i:02}" for i, m in enumerate("jan feb mar apr may jun jul aug sep oct nov dec".split(), 1)}
_MONTH = r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
_PERIOD = re.compile(
    rf"\b(?:(in|during|since|as of|by|until|before|after|from|on|at(?=\s+the\s+(?:end|start|beginning)\b))\s+)?(?:the\s+)?(?:(?:early|mid|late|end of|start of|beginning of)[\s-]+)?"
    rf"(?:\d{{1,2}}\s+)?(?:({_MONTH})\.?\s+(?:\d{{1,2}},?\s+)?)?\b((?:1[5-9]|20)\d\d)\b",
    re.I,
)
_CURRENT = frozenset(
    "now today current currently present presently early late former formerly previou previously once time".split()
)
_OFFICE = re.compile(r"C[A-Z]O")
_HONORIFIC = frozenset("dr mr mrs ms prof professor sir dame".split())


def _time(text: str) -> tuple[str | None, str | None, bool, str]:
    """(time asked about, tense, event in that period, the text without the time expression)"""
    past = re.search(r"\b(?:former(?:ly)?|previous(?:ly)?|used to|once|original(?:ly)?|old)\b", text, re.I)
    was = re.search(r"\b(?:was|were|did|had)\b", text, re.I)
    tense = "past" if past else None if was else "now"
    m = next((m for m in _PERIOD.finditer(text) if m.group(1)), None)
    if m is None:
        return None, tense, False, text
    rest = text[: m.start()] + " " + text[m.end() :]
    word = m.group(1).lower()
    if word == "before":
        return None, "past", False, rest
    month = _MONTHS.get((m.group(2) or "")[:3].lower())
    return m.group(3) + (f"-{month}" if month else ""), tense, word in ("in", "during", "on"), rest


def _expects(q: str) -> str | None:
    q = q.lower()
    if re.search(r"\bhow (?:many|much|large|big|high|long|tall|deep|heavy|far|fast)\b|\bwhat (?:number|percentage|amount)\b", q):
        return "number"
    if re.search(r"\bwhen (?:should|must|can|may|to|do (?:you|we|i|they|people))\b", q):
        return None  # "when the grains are yellow" answers it as well as a date
    if re.search(r"\bwhen\b|\b(?:what|which) (?:year|date|month|day)\b", q):
        return "when"
    if re.search(r"\bwhere\b|\b(?:what|which) (?:city|country|location|place)\b", q):
        return "where"
    if re.search(r"\bwho(?:m|se)?\b", q):
        return "who"
    return None


def read_question(full: str, links: list[LinkedEntity]) -> Question:
    at, tense, event, text = _time(full)
    text = re.sub(r"\bin order to \w+", " ", text)  # a purpose, not a condition on the answer
    names = [m.group(1) for m in re.finditer(r"[\"“]([^\"”]{2,80})[\"”]", text)]
    for m in _NAME.finditer(text):
        # "Acme's CEO" is the name Acme and a word for what is asked about it.
        for n, part in enumerate(re.split(r"(?:['’]s|(?<=s)['’])\s+", m.group())):
            words = re.sub(r"['’]s\b", "", part).rstrip(".'’-").split()
            # A capital at the start of a sentence says nothing about the word.
            if n == 0 and (m.start() == 0 or re.search(r"[.?!]\s+$", text[: m.start()])):
                while words and (words[0].lower() in STOP | _REQUESTS or (len(words) == 1 and words[0][1:].islower())):
                    words = words[1:]
            # "CEO of Helios" names Helios; "CEO" is the relation asked for.
            while words and (
                words[0].lower().rstrip(".") in STOP | _HONORIFIC or intents_of(words[0]) or _OFFICE.fullmatch(words[0])
            ):
                words = words[1:]
            words = [w for w in words if not re.fullmatch(r"(?:1[5-9]|20)\d\d", w)]  # a year is a time, not a name
            while (
                words
                and words[-1][:3].lower() in _MONTHS
                and re.search(rf"\b{re.escape(words[-1])}\s+(?:\d+,?\s+)?\d{{4}}\b", text)
            ):
                words.pop()
                while words and words[-1] in ("of", "de"):
                    words.pop()
            if words:
                names.append(" ".join(words))
    # Linked by similarity only is not proof that the question's name exists in the corpus.
    firm = [link for link in links if link.method != "embedding"]
    names = list(dict.fromkeys(names))
    in_names = {t for n in names for t in terms(n)} | {t for link in firm for t in terms(link.matched_text)}
    # An event has to be dated in the evidence; "as of 2024" only selects among facts.
    timed = {t for t in terms(full) - terms(text) if t[:3] not in _MONTHS} if event else set()
    return Question(
        text=full,
        expects=_expects(text),
        names=tuple(names),
        attributes=frozenset(t for t in (terms(text) | timed) - in_names if t not in GENERIC and t not in _CURRENT),
        intents=intents_of(text),
        linked_ids=frozenset(link.entity.id for link in firm),
        links=tuple(firm),
        at=at,
        tense=tense,
        dated_event=event,
    )


def fits_expected(sentence: str, question: Question) -> bool:
    """Could this sentence hold the kind of thing asked for? Words already in the question do not count."""
    if question.expects is None:
        return True
    rest = sentence
    for name in (*question.names, *(link.matched_text for link in question.links)):
        rest = re.sub(re.escape(name), " ", rest, flags=re.I)
    if question.expects == "when":
        # "When is the gate locked?": an hour, a weekday, a season or a condition. "When was it built?" wants a date.
        return bool(DATE.search(rest) or _HABIT.search(question.text) and TIMING.search(rest))
    if question.expects == "number":
        return bool(NUMBER.search(rest))
    if question.expects == "where":
        return bool(_PLACE.search(rest))
    rest = re.sub(
        r"\b(?:January|February|March|April|May|June|July|August|September|October|November|December|[A-Z][a-z]+days?)\b",
        "",
        rest,
    )
    return any(w.lower() not in STOP for w in re.findall(r"(?<![.!?] )(?<!^)\b[A-Z]\w+|^[A-Z]\w+ [A-Z]\w+", rest))
