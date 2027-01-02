"""From a typed message to a plain question: wrapping words off, short forms filled in, other words for the same thing."""

from __future__ import annotations

import re
from collections.abc import Mapping

from ..retrieval.text import content_terms, stem

_LEAD = re.compile(
    r"""^(?:
      (?:hey|hi|hello|ok(?:ay)?|so|well|um+|uh+|hm+|please|just|also|actually|basically|sorry|quick\ question|question|my\ question\ is)\b[\s,.:;!-]*(?=\w)
      |(?:let(?:['’]?s|\ us)\ (?:say|suppose|assume)|say|suppose|imagine)\b[\s,.:;-]*(?=(?:when|how|what|where|who|which|why|i|we|if)\b)
      |(?:can|could|would|will)\ you\ (?:please\ |kindly\ |maybe\ )?(?:tell|explain|show|remind|inform)(?:\ (?:to\ )?(?:me|us))?\ (?=(?:when|how|what|where|who|which|why|if|whether)\b)
      |(?:please\ )?(?:tell|inform)\ (?:me|us)\ (?=(?:when|how|what|where|who|which|why|if|whether)\b)
      |(?:i|we)(?:['’](?:d|m)|\ would|\ am|\ just|\ really)?\ (?:just\ |really\ )?(?:want(?:ed)?|need|like|have|trying)\ to\ (?:know|ask|find\ out|understand|check|learn)(?:\ about)?\b[\s,:-]*(?=\w)
      |(?:i['’]?m|i\ am)\ (?:just\ )?(?:wondering|curious|not\ sure|asking)(?:\ about)?\b[\s,:-]*(?=\w)
      |(?:do|did)\ you\ (?:know|have\ any\ idea)(?:\ about)?\ (?=(?:when|how|what|where|who|which|why|if|whether)\b)
      |any\ (?:idea|clue)s?(?:\ about)?\b[\s,:-]*(?=(?:when|how|what|where|who|which|why|if|whether)\b)
    )""",
    re.I | re.X,
)  # fmt: skip
_LAST = re.compile(r"^(?:i|we|my|our)\b[^?]{3,}?[,.;]\s+((?:when|how|what|where|who|which|why)\b[^,;]+)$", re.I)
_LEANING = re.compile(r"\b(?:it|its|they|them|their|this|that|these|those|he|she|him|her|one|ones)\b", re.I)
_TAIL = re.compile(r"[\s,.!?]*\b(?:please|thanks|thank you|thx|asap|if you (?:can|know)|any idea|do you know)\b[\s.!?]*$", re.I)
_TO = re.compile(r"^(when|where|how|what|which\s+\w+|who|how\s+(?:much|many|often|long|far)(?:\s+\w+)?)\s+to\s+(?=[a-z])", re.I)
_BEST = re.compile(
    r"^(?:the\s+)?(best|right|ideal|correct|usual|good)\s+(time|season|month|way|place|temperature)\s+(to|for|of)\s+", re.I
)
_ASKS = re.compile(
    r"^(?:who|whom|whose|what|which|when|where|why|how|is|are|was|were|do|does|did|can|could|has|have|had|will|would|should)\b",
    re.I,
)

_INVERTED = re.compile(
    r"^(?:who|which|what(?!\s+the\b)|how\s+(?:many|much)|(?:(?:when|where|why|how)(?:\s+(?:long|often|far|big|old|soon))?\s+)?"
    r"(?:is|are|was|were|do|does|did|can|could|has|have|had|will|would|should|must))\b",
    re.I,
)


def unwrapped(text: str) -> str:
    """The question inside "ok so can you tell me when ... please". Something has to be left to ask about."""
    out = text.strip()
    for _ in range(6):
        shorter = _LEAD.sub("", out, count=1).strip()
        if shorter == out or not content_terms(shorter):
            break
        out = shorter
    # "I want to bake, how hot does the oven need to be?": the question, if it can stand alone.
    if (m := _LAST.search(out)) and len(content_terms(m[1])) >= 2 and not _LEANING.search(m[1]):
        out = m[1]
    shorter = _TAIL.sub("", out)
    return shorter if shorter != out and content_terms(shorter) else out


def full_question(text: str) -> str:
    """ "when to harvest rice" as a sentence. Word order and words stay, so a search finds the same and a person sees what was understood."""
    out = text.strip()
    if m := _TO.match(out):
        asks = m[1]
        out = f"{asks} {'do' if asks.lower() == 'how' else 'should'} you {out[m.end() :]}"
    elif m := _BEST.match(out):
        out = f"What is the {out.removeprefix('the ').removeprefix('The ')}"
    if out != text.strip() or _ASKS.match(out):
        out = out[:1].upper() + out[1:]
        out = re.sub(r"\?{2,}$", "?", out)
        out = out.rstrip(" .!") if out.rstrip()[-1:] in ".!" else out
        if not out.endswith("?") and _INVERTED.match(out) and not re.search(r"[.?!]\s+\S", out):
            out += "?"
    return out


# Words that stand for the same thing in a question and in its source. Only those that the documents contain are searched for.
_SAME = [
    "harvest cut cutting reap pick picking gather", "sow plant planting seed", "water irrigate irrigation watering", "begin start commence open launch",
    "end finish stop close expire", "buy purchase acquire acquisition bought", "sell sale sold", "cost price fee charge rate fare", "pay salary wage wages earn",
    "boss manager head chief director leader lead runs supervisor", "chief executive ceo", "worker employee staff personnel workforce", "fix repair mend restore",
    "holiday leave vacation", "ill sick sickness illness", "doctor physician gp", "car vehicle van", "big large size", "weight weigh weighs heavy kg kilograms",
    "height tall high", "length long", "width wide", "deadline due", "refund reimburse reimbursement reimbursed refunded money", "allowed permitted may", "forbidden banned prohibited",
    "phone telephone call number", "email contact", "clean wash rinse", "throw discard dispose", "keep store storage stored", "change replace swap replacement",
    "broken fault faulty damaged", "error failure fault", "reason because cause caused", "build built construct constructed builder", "make makes manufacture produce maker",
    "founded established started set", "location located based office headquarters", "lives home resident", "born birth", "died death", "author wrote written writer",
    "teacher tutor instructor", "pupil student", "lesson class", "bag luggage baggage", "ticket pass", "late delay delayed", "fast quick speed", "safe safety",
    "oven bake baking", "heat temperature hot degrees", "freeze frozen freezer", "minutes time long", "need require requires needed", "parcel package delivery",
    "landlord owner owns", "rent lease", "guarantee warranty", "instructions manual guide", "meeting session", "signed agreed contract agreement", "tire tyre tires tyres", "lubricate lubricated oil oiled grease greased", "bike bicycle cycle",
    "kid kids child children", "teacher teaches taught", "absent absence ill sick away", "fly flight flights plane", "noise noisy squeal squeak loud",
    "ready ripe", "max maximum limit", "min minimum least", "swap swapped replace replaced exchange", "distance mileage kilometres miles", "supplier vendor supplies",
]  # fmt: skip
_GROUPS: dict[str, list[str]] = {}
for _group in _SAME:
    for _word in _group.split():
        _GROUPS.setdefault(_word, []).extend(w for w in _group.split() if w != _word)
MAX_REWORDED = 3


def _base(word: str) -> str | None:
    for end, more in (("", ""), ("s", ""), ("es", ""), ("ed", ""), ("ed", "e"), ("ing", ""), ("ing", "e")):
        if word.endswith(end) and (bare := word[: len(word) - len(end)] + more) in _GROUPS:
            return bare
    return None


def has_other_words(word: str) -> bool:
    return _base(word) is not None


_STEMS = {stem(w): others for w, others in _GROUPS.items()}


def synonyms(stemmed: str) -> list[str]:
    return _STEMS.get(stemmed, [])


def reworded(question: str, counts: Mapping[str, int]) -> list[str]:
    """The question with one word replaced by another for the same thing, where the reader's documents have that one: "watering" ->
    "irrigation". The commonest first. A word the documents do not have can also be the end of one they have: "cane" -> "sugarcane"."""
    asked = content_terms(question)
    swaps: list[tuple[int, str, str]] = []
    for t in asked:
        if base := _base(t):
            known = [w for w in dict.fromkeys(_GROUPS[base]) if w in counts and stem(w) not in {stem(a) for a in asked}]
            swaps += [(counts[w], t, w) for w in sorted(known, key=lambda w: (-counts[w], w))[:2]]
        elif len(t) >= 4 and t not in counts and f"{t}s" not in counts:
            longer = [w for w in counts if w.endswith(t) and len(w) >= len(t) + 3]
            swaps += [(counts[longer[0]], t, longer[0])] if len(longer) == 1 else []
    swaps.sort(key=lambda s: (-s[0], s[1], s[2]))
    out = [re.sub(rf"(?<!\w){re.escape(old)}(?!\w)", new, question, count=1, flags=re.I) for _, old, new in swaps[:MAX_REWORDED]]
    return [q for q in dict.fromkeys(out) if q != question]
