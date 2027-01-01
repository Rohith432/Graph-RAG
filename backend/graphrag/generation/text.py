"""Small text tools: sentences with exact spans, question terms, named things and the expected kind of answer."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from ..models import LinkedEntity
from .statements import GENERIC, intents_of

STOP = frozenset(
    "a an the and or but if of in on at to from by for with about into over after before between during through as is are was were "
    "be been being am do does did done has have had having will would can could should may might must shall not no nor so than then "
    "that this these those there here it its they them their he him his she her hers we us our you your i me my who whom whose which "
    "what when where why how many much any some all each every other another such same own also only just very more most both "
    "please tell give list explain describe show me name say says said according document documents text source sources".split()
)
_ABBREVIATION = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|Prof|Inc|Ltd|Co|Corp|No|St|vs|etc|approx|e\.g|i\.e)|\b[A-Z])\.$")
_BREAK = re.compile(r"(?<=[.!?])[\"')\]”’]*\s+(?=[\"'(\[“‘]?[A-Z0-9])|\n\s*\n|\n(?=\s*(?:[-*•|#]|\d+[.)]\s))")
DATE = re.compile(
    r"\b(?:1[5-9]|20)\d\d\b|\b(?:Jan|Feb|Mar|Apr|May|June?|July?|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.? \d{1,2}\b|\b\d{1,2}/\d{1,2}/\d{2,4}\b"
)
_NUMBER_WORDS = "one two three four five six seven eight nine ten eleven twelve twenty thirty forty fifty hundred thousand million billion dozen"
NUMBER = re.compile(r"\d|\b(?:" + _NUMBER_WORDS.replace(" ", "|") + r")\b", re.I)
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


def stem(word: str) -> str:
    word = word.lower().removesuffix("'s").removesuffix("’s")
    if len(word) > 4 and word.endswith("ies"):
        return word[:-3] + "y"
    for suffix in ("ing", "ed", "es", "s", "e"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3 and not word.endswith("ss"):
            return word[: -len(suffix)]
    return word


def terms(text: str) -> set[str]:
    return {
        stem(w)
        for w in re.findall(r"\w+(?:['’]s)?", text)
        if w.lower().removesuffix("'s") not in STOP and (len(w) > 1 or w.isdigit())
    }


def squash(text: str) -> str:
    """Lower-case words separated by single spaces, for containment tests on whole words."""
    return " " + " ".join(re.findall(r"\w+", re.sub(r"['’]s\b", "", text.lower()))) + " "


@dataclass(frozen=True)
class Question:
    text: str
    expects: str | None  # "who" | "when" | "where" | "number"
    names: tuple[str, ...]  # specific named things that the evidence has to contain
    attributes: frozenset[str]  # content terms that are not part of a name
    intents: frozenset[str] = field(default_factory=frozenset)  # relations the wording asks about
    linked_ids: frozenset[str] = field(default_factory=frozenset)
    links: tuple[LinkedEntity, ...] = ()


def _expects(q: str) -> str | None:
    q = q.lower()
    if re.search(r"\bhow (?:many|much)\b|\bwhat (?:number|percentage|amount)\b", q):
        return "number"
    if re.search(r"\bwhen\b|\b(?:what|which) (?:year|date|month|day)\b", q):
        return "when"
    if re.search(r"\bwhere\b|\b(?:what|which) (?:city|country|location|place)\b", q):
        return "where"
    if re.search(r"\bwho(?:m|se)?\b", q):
        return "who"
    return None


def read_question(text: str, links: list[LinkedEntity]) -> Question:
    names = [m.group(1) for m in re.finditer(r"[\"“]([^\"”]{2,80})[\"”]", text)]
    for m in _NAME.finditer(text):
        words = re.sub(r"['’]s\b", "", m.group()).rstrip(".'-").split()
        # A capital at the start of a sentence says nothing about the word.
        if m.start() == 0 or re.search(r"[.?!]\s+$", text[: m.start()]):
            while words and (words[0].lower() in STOP or (len(words) == 1 and words[0][1:].islower())):
                words = words[1:]
        # "CEO of Helios" names Helios; "CEO" is the relation asked for.
        while words and (words[0].lower() in STOP or intents_of(words[0])):
            words = words[1:]
        if words:
            names.append(" ".join(words))
    # Linked by similarity only is not proof that the question's name exists in the corpus.
    firm = [link for link in links if link.method != "embedding"]
    names = list(dict.fromkeys(names))
    in_names = {t for n in names for t in terms(n)} | {t for link in firm for t in terms(link.matched_text)}
    return Question(
        text=text,
        expects=_expects(text),
        names=tuple(names),
        attributes=frozenset(t for t in terms(text) - in_names if t not in GENERIC),
        intents=intents_of(text),
        linked_ids=frozenset(link.entity.id for link in firm),
        links=tuple(firm),
    )


def fits_expected(sentence: str, question: Question) -> bool:
    """Could this sentence hold the kind of thing asked for? Words already in the question do not count."""
    if question.expects is None:
        return True
    rest = sentence
    for name in (*question.names, *(link.matched_text for link in question.links)):
        rest = re.sub(re.escape(name), " ", rest, flags=re.I)
    if question.expects == "when":
        return bool(DATE.search(rest))
    if question.expects == "number":
        return bool(NUMBER.search(rest))
    if question.expects == "where":
        return bool(_PLACE.search(rest))
    return any(w.lower() not in STOP for w in re.findall(r"(?<![.!?] )(?<!^)\b[A-Z]\w+|^[A-Z]\w+ [A-Z]\w+", rest))
