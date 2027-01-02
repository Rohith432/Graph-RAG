"""What a document title may decide: whom "we", "the company" or a bullet point without a subject stands for.

The title never adds an entity or a mention. If the chunk does not hold the name, the relationship is marked (title_endpoint), and
the graph keeps it only when the same document mentions that entity somewhere.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Sequence
from functools import lru_cache

from ..models import RawEntity

TYPES = ("ORGANIZATION", "PRODUCT", "PROJECT", "TECHNOLOGY")
_MAX = 200

# "Acme Annual Report 2023" is about Acme. Any other word after the name may belong to a longer name ("Acme Cloud").
_DOCUMENT_WORDS = (
    r"(?:overview|architecture|handbook|guide|manual|wiki|faq|onboarding|introduction|summary|brief|briefing|notes|minutes|update|"
    r"status|report|annual|quarterly|monthly|weekly|yearly|employee|staff|company|team|engineering|technical|internal|strategy|"
    r"policy|policies|plan|specification|spec|documentation|docs|readme|design|deck|presentation|slides|fact|sheet|history|newsletter|bulletin|magazine|register|agenda|website|home ?page|profile|programme|prospectus|"
    r"q[1-4]|v?\d[\d.]*|at a glance|about us)"
)
_TAIL = re.compile(rf"(?:\s+{_DOCUMENT_WORDS})+", re.IGNORECASE)
_LEAD = re.compile(r"(?:(?:the|about|inside|introducing|welcome to|introduction to|overview of|about the)\s+)?", re.IGNORECASE)
_BEFORE = re.compile(r"(?:\b(?:of|at)\s+|:\s+|\s[-–—|]\s+)(?:the\s+)?$", re.IGNORECASE)
_AFTER = re.compile(r"$|['’]s\b|:\s|\s+[-–—|(]")
# Written by someone else about the named one: "we" is the writer.
_OUTSIDER = re.compile(
    r"\b(?:review|audit|case study|assessment|analysis|interview|comparison|alternatives?|proposal|competitors?|customers?|vendors?|"
    r"suppliers?|investigation|lawsuit|complaint|news|article|benchmark|evaluation|due diligence|lessons|letter to|versus|vs)\b",
    re.IGNORECASE,
)


def clean(title: str | None) -> str | None:
    """One short line: it goes into cache keys and prompts."""
    return " ".join((title or "").split())[:_MAX].strip() or None


def wrap(title: str | None, text: str) -> str:
    """The data block of an extraction prompt. Without a title it is the passage alone."""
    return f"Document title: {title}\n\n{text}" if title else text


def _leads(title: str, name: str) -> bool:
    """The title is about this name: it starts with it, or ends with 'of Name' or ': Name'."""
    for m in re.finditer(rf"(?<!\w){re.escape(name)}(?!\w)", title):
        before, after = title[: m.start()], title[m.end() :]
        tail = _TAIL.match(after)
        if not _AFTER.match(after[tail.end() :] if tail else after):
            continue
        if _LEAD.fullmatch(before) or _BEFORE.search(before) and (not after or tail and tail.end() == len(after)):
            return True
    return False


@lru_cache(maxsize=256)
def _names(title: str) -> tuple[tuple[int, int], ...]:
    from .entities import offline_entities

    return tuple((e.start, e.end) for e in offline_entities(title).entities if e.type in (*TYPES, "PERSON"))


def subject(title: str | None, entities: Sequence[RawEntity], full: Callable[[str], str]) -> tuple[str, str] | None:
    """(full name, type) of the one organization, product or project that the title is about. Entities of the chunk decide
    first; without one the title is read alone. `full` maps a short form or alias to the name it stands for."""
    if not title or _OUTSIDER.search(title):
        return None
    if not any(_leads(title, e.name) for e in entities if e.type in TYPES):
        found = _alone(title)
        return found and (full(found[0]), found[1])
    inside = [e for e in entities if e.type in TYPES and re.search(rf"(?<!\w){re.escape(e.name)}(?!\w)", title)]
    inside = [e for e in inside if not any(e.name != o.name and e.name in o.name for o in inside)]
    if len({full(e.name) for e in inside}) != 1 or not any(_leads(title, e.name) for e in inside):
        return None
    spans = [m.span() for e in inside for m in re.finditer(re.escape(e.name), title)]
    if any(all(z <= a or b <= s for a, b in spans) for s, z in _names(title)):
        return None  # the title names someone else too
    return full(inside[0].name), inside[0].type


@lru_cache(maxsize=256)
def _alone(title: str) -> tuple[str, str] | None:
    """The name a title is about, read without any other text."""
    from .entities import offline_entities

    words = [m.span() for m in re.finditer(r"\S+", title)]
    leads = len(_LEAD.match(title)[0])  # type: ignore[index]
    starts = [s for s, _ in words if s == leads or _BEFORE.search(title[:s])]
    found: set[tuple[str, str]] = set()
    for s in starts:
        for _, z in words:
            name = re.sub(r"(?:['’]s|:)$", "", title[s:z]) if z > s else ""
            if name and not _TAIL.fullmatch(f" {name}") and _leads(title, name):
                found |= {
                    (e.name, e.type)
                    for e in offline_entities(name, name if name.isalpha() else None).entities
                    if e.name == name and e.type in TYPES
                }
                break  # a longer one would only add words such as "Handbook"
    if len(found) != 1:
        return None
    name, type_ = next(iter(found))
    spans = [m.span() for m in re.finditer(re.escape(name), title)]
    return None if any(all(z <= a or b <= s for a, b in spans) for s, z in _names(title)) else (name, type_)


_EVENT = re.compile(
    r"(?:the )?(?P<name>(?:[A-Z0-9][\w'’&-]*|of|for|on|the|and) (?:[\w'’&-]+ )*?(?:Summit|Conference|Festival|Congress|Symposium|Convention|Forum|Fair|Expo|"
    r"Workshop|Hackathon|Championships?|Tournament|Games|Week)(?: (?:\d{4}|[IVX]+))?)(?=$|[:,–—(-]| [–—-]| (?:programme|program|schedule|agenda)\b)",
    re.IGNORECASE,
)


def event(title: str | None) -> tuple[str, str] | None:
    """The event a programme is about: 'Northern Energy Summit 2024', 'Harvest Festival: programme'."""
    m = _EVENT.match(title) if title else None
    return (m["name"], "EVENT") if m and m["name"][0].isupper() and not _OUTSIDER.search(title or "") else None


def someone_speaks(text: str, at: int) -> bool:
    """Whether this place may be somebody's own words: inside quotation marks, after 'Name:', or beside 'said'. "We" is then the
    speaker, who need not be the one in the title."""
    first = max((m.end() for m in re.finditer(r"\n\s*\n", text[:at])), default=0)
    after = re.search(r"\n\s*\n", text[at:])
    last = at + after.start() if after else len(text)
    before, rest, whole = text[first:at], text[at:last], text[first:last]
    if whole.count('"') % 2 or before.count('"') % 2:
        return True
    for opening, closing in ("“”", "«»"):
        nearest = re.search(f"[{opening}{closing}]", rest)
        if before.count(opening) > before.count(closing) or nearest and nearest[0] == closing:  # may have opened in another chunk
            return True
    line = before[before.rfind("\n") + 1 :]
    if re.search(r"(?:^|\s)[‘'](?=\w)[^'’]*$", before) or re.match(r"[\s>*_-]*[^\s:][^:.]{0,40}:\s", line + " "):
        return True
    a = max(line.rfind(c) for c in ".!?") + 1
    sentence = line[a:] + (re.match(r"[^.!?\n]*", rest) or [""])[0]
    return re.search(r"\b(?:said|says|told|tells|according to|replied|writes|wrote|asked|added|stated)\b", sentence) is not None


def trimmed(name: str, title: str | None) -> str | None:
    """'Acme Overview', a heading that repeats the title -> 'Acme'. None when the name does not open the title like that."""
    if not title or not title.startswith(name):
        return None
    for m in re.finditer(r"\s+", name):
        if _TAIL.fullmatch(name, m.start()):
            return None if _TAIL.fullmatch(" " + name[: m.start()]) else name[: m.start()]
    return None
