"""Plain sentences for assertions, and the question words that ask for each relation."""

from __future__ import annotations

import re

from ..models import Assertion

# relation -> (subject first, object first, pattern of question or sentence words that express it)
_T: dict[str, tuple[str, str, str]] = {
    "WORKS_FOR": ("{s} works for {o}", "{o} employs {s}", r"works?|worked|working|employ\w*|employer|job"),
    "LEADS": ("{s} leads {o}", "{o} is led by {s}", r"leads?|led|leader|heads?|headed|manages?|managed|manager|directs?|directed|director|runs?|in charge"),
    "HAS_CEO": ("{s} has {o} as its CEO", "{o} is the CEO of {s}", r"ceo|chief executive(?: officer)?|boss|runs|leads?|led"),
    "FOUNDED": ("{s} founded {o}", "{o} was founded by {s}", r"(?:co-?)?found(?:ed|er|ers)?|created|creator|established|started"),
    "MEMBER_OF": ("{s} is a member of {o}", "{o} has {s} as a member", r"members?|membership|belongs?|joined"),
    "BORN_IN": ("{s} was born in {o}", "{o} is the birthplace of {s}", r"born|birthplace"),
    "HEADQUARTERED_IN": ("{s} is headquartered in {o}", "{o} is home to the headquarters of {s}", r"headquarter(?:s|ed)?|head office|hq|based|located|location"),
    "LOCATED_IN": ("{s} is located in {o}", "{o} is the location of {s}", r"located|location|based|situated|takes? place|took place|held"),
    "PART_OF": ("{s} is part of {o}", "{o} includes {s}", r"parts?|components?|divisions?|teams?|belongs?|includes?"),
    "SUBSIDIARY_OF": ("{s} is a subsidiary of {o}", "{o} owns {s}", r"subsidiar\w+|owns?|owned|owner|parent"),
    "ACQUIRED": ("{s} acquired {o}", "{o} was acquired by {s}", r"acquir\w*|acquisitions?|bought|buys?|purchas\w*|took over|takeover|owns?|owned|owner"),
    "DEVELOPS": ("{s} develops {o}", "{o} is developed by {s}", r"develop\w*|builds?|built|makes?|made|maker|maintain\w*|created?|creator|produc\w+"),
    "USES": ("{s} uses {o}", "{o} is used by {s}", r"uses?|used|using|runs on"),
    "DEPENDS_ON": ("{s} depends on {o}", "{o} is required by {s}", r"depend\w*|requires?|required|built on|needs?|relies|rely"),
    "AUTHORED": ("{s} wrote {o}", "{o} was written by {s}", r"wrote|written|writes?|authors?|authored|published"),
    "PARTICIPATED_IN": ("{s} took part in {o}", "{o} had {s} as a participant", r"participat\w+|took part|take part|involved|attend\w*"),
    "PARTNERS_WITH": ("{s} partners with {o}", "{o} partners with {s}", r"partner\w*|collaborat\w*|alliance"),
    "COMPETES_WITH": ("{s} competes with {o}", "{o} competes with {s}", r"compet\w+|rivals?"),
    "SUCCEEDED_BY": ("{s} was succeeded by {o}", "{o} succeeded {s}", r"succe(?:ed\w*|ssor)|replac\w+|followed|predecessor"),
    "FOUNDED_ON": ("{s} was founded on {o}", "{s} was founded on {o}", r"founded|founding|established|started|created"),
    "BORN_ON": ("{s} was born on {o}", "{s} was born on {o}", r"born|birthday|birth"),
}  # fmt: skip
_WORDS = {name: re.compile(rf"\b(?:{t[2]})\b", re.I) for name, t in _T.items()}

# Question words that say what kind of thing is wanted, not which fact. Stored as stems (see text.stem).
GENERIC = frozenset(
    "company compani organization organisation firm person people year date month day city country place number amount thing kind type "
    "main key overall theme topic summary summariz summaris overview corpu collection relat relationship relation connect connection link "
    "between path information detail fact know role work happen happened involv various different".split()
)


def intents_of(text: str) -> frozenset[str]:
    return frozenset(name for name, pattern in _WORDS.items() if pattern.search(text))


def expresses(text: str, relation: str) -> bool:
    return relation in _WORDS and bool(_WORDS[relation].search(text))


def statement(a: Assertion, *, object_first: bool = False) -> str:
    """One sentence without a final full stop."""
    if a.relation in _T:
        text = _T[a.relation][1 if object_first else 0].format(s=a.subject, o=a.object)
        if a.literal and len(a.object) < 10:  # a year or a month has no day
            text = text.replace(" on " + a.object, " in " + a.object)
    else:
        text = f"{a.subject} {a.raw_predicate} {a.object}"
    if a.polarity == "negative":
        text = f"A source denies that {text}"
    if a.role:
        text += f" (role: {a.role})"
    if a.valid_from and a.valid_to:
        text += f" (from {a.valid_from} to {a.valid_to})"
    elif a.valid_from or a.valid_to:
        text += f" (from {a.valid_from})" if a.valid_from else f" (until {a.valid_to})"
    return text + (" (since superseded)" if a.status == "superseded" else "")


# The active verb's doer is the object here: in HAS_CEO(Acme, Ann), "who leads Acme?" asks for the object.
INVERTED = frozenset({"HAS_CEO", "SUCCEEDED_BY", "SUBSIDIARY_OF"})


def asked_side(question: str, name: str) -> str | None:
    """'subject' (doer) or 'object' of the question's verb: the role of the named entity, when the wording is clear."""
    n = re.escape(name)
    if re.search(rf"\bby (?:the )?{n}\b", question, re.I) or re.search(
        rf"\b(?:did|does|has|have)\s+(?:the )?{n}\b", question, re.I
    ):
        return "subject"
    if re.search(rf"\b(?:was|were|is|are)\s+(?:the )?{n}\s+\w+", question, re.I) and re.search(
        r"\b\w+(?:ed|t|en) by\b", question, re.I
    ):
        return "object"
    if re.search(
        rf"\b(?:who|what|which(?: \w+)?)\s+(?!(?:is|are|was|were|do|does|did|has|have)\b)\w+\s+(?:the )?{n}\b", question, re.I
    ):
        return "object"
    return None
