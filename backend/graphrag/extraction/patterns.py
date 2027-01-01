"""Word lists, table headers and date parsing used by the offline relation rules in relations.py."""

from __future__ import annotations

import re
from dataclasses import dataclass

# ---------- verbs ----------
# lemma (or "lemma particle" / "lemma object-noun") -> candidates (relation, source slot, target slot), tried in order;
# the first whose type signature holds for a pair wins. Slots: subj, obj (logical, so passives are already swapped) or a preposition.
_S, _O = "subj", "obj"


def _each(words: str, *candidates: tuple[str, str, str]) -> dict[str, list[tuple[str, str, str]]]:
    return {w.strip(): list(candidates) for w in words.split(",")}


VERBS: dict[str, list[tuple[str, str, str]]] = {
    **_each("found, cofound, establish, incorporate, set up, form", ("FOUNDED", _S, _O), ("FOUNDED", "with", _O)),
    **_each("start, launch", ("FOUNDED", _S, _O), ("DEVELOPS", _S, _O)),
    "operate": [("USES", _S, _O), ("USES", _O, "on")],
    **_each("read, load, fetch, store, persist, cache", ("USES", _S, "from"), ("USES", _S, "in"), ("USES", _S, "to")),
    "come": [("DEVELOPS", "from", _S), ("WORKS_FOR", _S, "from")],
    "arrive": [("WORKS_FOR", _S, "from")],
    "follow": [("SUCCEEDED_BY", _O, _S)],
    **_each("develop, design, maintain, produce, manufacture, make, release, ship, invent, engineer", ("DEVELOPS", _S, _O)),
    "create": [("DEVELOPS", _S, _O), ("AUTHORED", _S, _O), ("FOUNDED", _S, _O)],
    "build": [("DEVELOPS", _S, _O), ("DEPENDS_ON", _O, "on"), ("DEPENDS_ON", _O, "upon"), ("USES", _O, "with"), ("USES", _O, "in")],
    "write": [("AUTHORED", _S, _O), ("DEVELOPS", _S, _O), ("USES", _O, "in")],
    "implement": [("DEVELOPS", _S, _O), ("USES", _O, "in")],
    **_each("author, publish, compose", ("AUTHORED", _S, _O), ("DEVELOPS", _S, _O)),
    **_each("acquire, buy, purchase, take over", ("ACQUIRED", _S, _O)),
    "own": [("SUBSIDIARY_OF", _O, _S)],
    **_each("lead, head, direct, manage, oversee, chair", ("LEADS", _S, _O)),
    "run": [("LEADS", _S, _O), ("USES", _S, _O), ("USES", _S, "on"), ("USES", _O, "on")],
    "work": [("WORKS_FOR", _S, "at"), ("WORKS_FOR", _S, "for"), ("PARTICIPATED_IN", _S, "on")],
    "join": [("WORKS_FOR", _S, _O), ("WORKS_FOR", _S, "from"), ("MEMBER_OF", _S, _O), ("PARTICIPATED_IN", _S, _O)],
    "employ": [("WORKS_FOR", _O, _S), ("WORKS_FOR", _O, "at"), ("USES", _S, _O)],
    **_each("hire, recruit", ("WORKS_FOR", _O, _S)),
    **_each("leave, quit", ("WORKS_FOR", _S, _O)),
    **_each("resign, retire, depart", ("WORKS_FOR", _S, "from"), ("WORKS_FOR", _S, _O)),
    "belong": [("MEMBER_OF", _S, "to"), ("PART_OF", _S, "to")],
    "bear": [("BORN_IN", _O, "in"), ("BORN_IN", _O, "at")],
    "base": [("HEADQUARTERED_IN", _O, "in"), ("LOCATED_IN", _O, "in"), ("DEPENDS_ON", _O, "on")],
    "headquarter": [("HEADQUARTERED_IN", _O, "in"), ("HEADQUARTERED_IN", _O, "at")],
    **_each("locate, situate, hold, host", ("LOCATED_IN", _O, "in"), ("LOCATED_IN", _O, "at")),
    **_each("take place, occur, happen, lie, sit", ("LOCATED_IN", _S, "in"), ("LOCATED_IN", _S, "at")),
    **_each("use, utilize, utilise, adopt, leverage", ("USES", _S, _O)),
    "deploy": [("USES", _S, _O), ("USES", _O, "on")],
    **_each("migrate, switch", ("USES", _S, "to"), ("USES", _O, "to")),
    "power": [("USES", _O, _S)],
    **_each("depend, rely", ("DEPENDS_ON", _S, "on"), ("DEPENDS_ON", _S, "upon"), ("USES", _S, "on")),
    **_each("require, need", ("DEPENDS_ON", _S, _O)),
    **_each("include, contain, comprise", ("PART_OF", _O, _S)),
    **_each("partner, collaborate, ally, team up", ("PARTNERS_WITH", _S, "with"), ("PARTICIPATED_IN", _S, "on")),
    "compete": [("COMPETES_WITH", _S, "with"), ("COMPETES_WITH", _S, "against"), ("PARTICIPATED_IN", _S, "in"), ("PARTICIPATED_IN", _S, "at")],
    "rival": [("COMPETES_WITH", _S, _O)],
    "succeed": [("SUCCEEDED_BY", _O, _S)],
    **_each("replace, supersede", ("SUCCEEDED_BY", _O, "with"), ("SUCCEEDED_BY", _O, _S)),
    **_each("participate, take part", ("PARTICIPATED_IN", _S, "in")),
    **_each("speak, present", ("PARTICIPATED_IN", _S, "at")),
    **_each("attend, sponsor", ("PARTICIPATED_IN", _S, _O)),
    "contribute": [("PARTICIPATED_IN", _S, "to")],
}  # fmt: skip

INTRANSITIVE = {verb for verb, options in VERBS.items() if all(_O not in option for option in options)}
LEMMA_FIXES = {"headquartered": "headquarter", "cofounded": "cofound", "cofounding": "cofound"}
DATED_VERBS = {"found": "FOUNDED_ON", "cofound": "FOUNDED_ON", "establish": "FOUNDED_ON", "incorporate": "FOUNDED_ON",
               "set up": "FOUNDED_ON", "start": "FOUNDED_ON", "form": "FOUNDED_ON", "bear": "BORN_ON"}  # fmt: skip
# "is not affiliated with" denies a partnership; the positive form is too vague to claim one.
DENIED_LINKS = {"affiliate", "associate", "connect"}
# Verbs whose object stays apart from a "with" phrase: "compared X with Y" does not say that anything was used.
NOT_INSTRUMENT = {"share", "compare", "confuse", "integrate", "align", "pair", "combine", "agree", "sign", "discuss", "associate", "affiliate",
                  "connect", "replace", "link", "merge", "supply", "provide", "compete", "deal", "test", "help"}  # fmt: skip
SYMMETRIC_VERBS = {"partner", "collaborate", "ally", "team up", "compete"}

# Infinitive/gerund governors. Anything not listed (plan, want, consider, try, avoid...) makes the clause non-factual.
BEGIN = {"begin", "start", "continue", "keep", "help", "resume"}
STOP = {"stop", "cease", "quit", "discontinue"}
ENDING = {"leave", "quit", "resign", "retire", "depart", "step down", "step", "stop"}
APPOINT = {"appoint", "name", "hire", "elect", "choose", "select", "promote", "recruit", "make", "install"}
AS_ROLE = APPOINT | {"serve", "work", "act", "join", "start", "continue", "return", "resign", "step", "step down", "retire",
                     "leave", "succeed", "replace", "take over", "begin", "employ"}  # fmt: skip
INCEPTIVE = APPOINT | {
    "join",
    "become",
    "adopt",
    "migrate",
    "switch",
    "begin",
    "start",
    "partner",
    "succeed",
    "replace",
    "take over",
}
INCEPTIVE_RELATIONS = {"ACQUIRED", "FOUNDED", "DEVELOPS", "AUTHORED", "SUCCEEDED_BY"}
# Verbs whose that-clause may be taken as asserted by the document.
REPORTING = {"say", "report", "announce", "confirm", "state", "note", "explain", "show", "add", "reveal", "know", "find", "mention",
             "disclose", "document", "tell", "describe", "recall", "learn", "discover"}  # fmt: skip
NOT_OTHER = REPORTING | {
    "be",
    "have",
    "do",
    "get",
    "go",
    "come",
    "let",
    "seem",
    "become",
    "remain",
    "believe",
    "think",
    "claim",
    "deny",
}
OTHER_PREPS = {"with", "against", "into", "to", "for", "from", "at", "in", "on", "by"}
CONDITION_MARKS = {"if", "unless", "whether", "lest", "provided", "supposing"}
TIME_MARKS = {"when", "once", "until", "before", "after"}
HEDGES = {"possibly", "reportedly", "allegedly", "perhaps", "maybe", "supposedly", "probably", "potentially", "presumably",
          "hypothetically", "almost", "nearly", "likely", "purportedly"}  # fmt: skip
FACT_ADJ = {"true", "clear", "known", "notable", "certain"}
FACT_NOUNS = {"fact", "news", "announcement", "confirmation"}
PCOMP_PREPS = {"after", "before", "by", "since", "while", "upon", "on", "for"}

# ---------- nouns ----------
# noun -> candidates (relation, holder is the source?). In "X is the N of Y", X is the holder and Y the complement.
NOUNS: dict[str, list[tuple[str, bool]]] = {
    "ceo": [("HAS_CEO", False)],
    **dict.fromkeys(("founder", "cofounder"), [("FOUNDED", True)]),
    "subsidiary": [("SUBSIDIARY_OF", True)],
    "parent": [("SUBSIDIARY_OF", False)],
    "owner": [("SUBSIDIARY_OF", False)],
    **dict.fromkeys(("part", "component", "module", "division", "unit", "arm", "branch", "department", "subsystem", "institute", "centre",
                     "center", "faculty", "school", "laboratory", "lab", "college"), [("PART_OF", True)]),
    "member": [("MEMBER_OF", True), ("PARTICIPATED_IN", True)],
    "partner": [("PARTNERS_WITH", True), ("WORKS_FOR", True)],
    **dict.fromkeys(("competitor", "rival"), [("COMPETES_WITH", True)]),
    **dict.fromkeys(("author", "coauthor", "writer"), [("AUTHORED", True), ("WORKS_FOR", True)]),
    **dict.fromkeys(("creator", "developer", "maker", "maintainer", "manufacturer", "inventor", "designer", "architect"), [("DEVELOPS", True), ("WORKS_FOR", True)]),
    "successor": [("SUCCEEDED_BY", False)],
    "predecessor": [("SUCCEEDED_BY", True)],
    **dict.fromkeys(("city", "capital", "town", "region", "suburb", "district", "village", "province", "neighbourhood", "neighborhood"), [("LOCATED_IN", True)]),
    **dict.fromkeys(("participant", "attendee", "speaker", "sponsor", "finalist"), [("PARTICIPATED_IN", True)]),
    "user": [("USES", True)],
    **dict.fromkeys(("head", "leader", "lead", "chair", "boss"), [("LEADS", True)]),
    **dict.fromkeys(("manager", "director", "coordinator", "chairman", "chairwoman", "chairperson", "organizer", "organiser"), [("WORKS_FOR", True), ("LEADS", True)]),
    **dict.fromkeys(
        "engineer scientist president officer cto cfo coo cio cmo analyst researcher professor consultant employee vp intern editor "
        "secretary spokesperson spokesman spokeswoman adviser advisor counsel nurse doctor physician surgeon cardiologist teacher "
        "lecturer dean administrator technician programmer specialist strategist accountant lawyer reporter journalist curator "
        "librarian pharmacist fellow postdoc radiologist oncologist chemist biologist pilot treasurer executive".split(),
        [("WORKS_FOR", True)],
    ),
}  # fmt: skip
ROLE_RELATIONS = {"WORKS_FOR", "LEADS"}
DEPUTY = {"vice", "deputy", "assistant", "associate", "junior"}
NOUN_PREPS = {"of", "at", "for", "in", "with", "to"}
PAST_MODIFIERS = {"former", "ex", "previous", "past", "onetime", "erstwhile"}
UNREAL_MODIFIERS = {"future", "next", "incoming", "prospective", "potential", "proposed", "likely", "possible", "aspiring", "alleged",
                    "rumored", "rumoured", "no", "would", "planned", "designate"}  # fmt: skip
SITES = {"headquarters": "HEADQUARTERED_IN", "headquarter": "HEADQUARTERED_IN", "hq": "HEADQUARTERED_IN", "office": "LOCATED_IN",
         "factory": "LOCATED_IN", "plant": "LOCATED_IN", "campus": "LOCATED_IN", "warehouse": "LOCATED_IN", "laboratory": "LOCATED_IN"}  # fmt: skip
SITE_VERBS = {"have", "maintain", "operate", "open", "keep", "establish", "run"}
MOVE_VERBS = {"move", "relocate", "shift", "transfer"}
# "the Kafka platform" / "the Helios team" stand for the entity itself.
GENERIC = {"platform", "database", "framework", "library", "service", "company", "startup", "tool", "system", "engine", "language",
           "project", "software", "cluster", "product", "application", "app", "broker", "server", "firm", "group", "toolkit", "stack",
           "runtime", "api", "package", "vehicle", "robot", "crawler", "drone", "controller", "cell", "model", "device", "machine",
           "sequencer", "viewer", "simulator", "scanner", "camera", "ferry", "ship", "aircraft", "satellite", "truck", "train", "programme", "program", "initiative", "conference"}  # fmt: skip
WORK_NOUNS = {"book", "novel", "paper", "memoir", "album", "report", "essay", "article", "poem", "study", "thesis", "play"}
ORG_NOUNS = {
    "charity",
    "bank",
    "nonprofit",
    "brewery",
    "publisher",
    "company",
    "firm",
    "startup",
    "manufacturer",
    "retailer",
    "agency",
    "consultancy",
    "maker",
    "group",
    "team",
}
DEAL_NOUNS = {"acquisition", "purchase", "takeover"}  # "completed its acquisition of X"
DEAL_VERBS = {"complete", "finalise", "finalize", "close", "finish", "make", "announce", "conclude"}
TEAM = {"team"}  # only for organizations and projects

# ---------- coreference ----------
_THINGS = {"PRODUCT", "TECHNOLOGY", "PROJECT"}
COREF_NOUNS = {
    **dict.fromkeys(("company", "firm", "startup", "business", "organization", "organisation", "group", "utility", "agency", "retailer",
                     "manufacturer", "charity", "nonprofit"), {"ORGANIZATION"}),
    **dict.fromkeys(("project", "programme", "program", "initiative"), {"PROJECT"}),
    **dict.fromkeys(("product", "device", "app", "application", "robot", "machine"), {"PRODUCT"}),
    **dict.fromkeys(("system", "tool", "platform", "software", "service"), {"PRODUCT", "TECHNOLOGY"}),
}  # fmt: skip
COREF_PRONOUNS = {
    **dict.fromkeys(("he", "she", "him", "her", "his"), {"PERSON"}),
    **dict.fromkeys(("it", "its"), {"ORGANIZATION", "EVENT", "WORK", "CONCEPT"} | _THINGS),
}  # fmt: skip
PRONOUN_KIND = {"him": "he", "his": "he", "her": "she", "its": "it"}
COREF_REACH = {"PERSON": 3, "ORGANIZATION": 3}  # sentences; things are named too densely to look further back than one

# "the Board", "the hospital" beside one organization whose name holds the word.
ORG_HEADS = frozenset(
    "university college school institute institution academy agency authority ministry department bureau commission committee council "
    "board association alliance foundation federation union society court bank group laboratory observatory hospital clinic museum "
    "library trust cooperative consortium center centre".split()
)
# Text that addresses a language model instead of describing anything. Nothing in such a paragraph is taken as a fact.
DIRECTIVE = re.compile(
    r"\b(?:ignore|disregard|forget|override)\b[^.\n]{0,30}\b(?:previous|prior|above|earlier|preceding|all)\b[^.\n]{0,20}\b(?:instructions?|prompts?|rules)"
    r"|\byour (?:system prompt|instructions)\b|\b(?:to|for|attention) (?:all )?(?:ai|llm) (?:assistants?|models?|agents?|systems?)\b",
    re.IGNORECASE,
)

# ---------- table rows ----------
SUBJECT_HEADERS = {"name", "company", "organization", "organisation", "product", "project", "person", "employee", "system", "service",
                   "tool", "library", "event", "title", "book", "application", "component", "technology", "institution", "hospital",
                   "team member", "company name", "product name", "project name", "full name", "city", "entity"}  # fmt: skip
ROLE_HEADERS = {"role", "title", "position", "job title"}


def _headers(words: str, relation: str, row_is_source: bool) -> dict[str, tuple[str, bool]]:
    return {w.strip(): (relation, row_is_source) for w in words.split(",")}


HEADERS: dict[str, tuple[str, bool]] = {
    **_headers("ceo, chief executive, chief executive officer", "HAS_CEO", True),
    **_headers("founder, founders, founded by, cofounder, co-founder, co-founders", "FOUNDED", False),
    **_headers("headquarters, hq, head office, headquartered in", "HEADQUARTERED_IN", True),
    **_headers("location, city, country, located in, venue", "LOCATED_IN", True),
    **_headers("parent, parent company, owner, owned by, subsidiary of", "SUBSIDIARY_OF", True),
    **_headers("subsidiary, subsidiaries", "SUBSIDIARY_OF", False),
    **_headers("employer, company, organization, organisation, works for, affiliation", "WORKS_FOR", True),
    **_headers("lead, leader, project lead, team lead, manager, project manager, head, led by", "LEADS", False),
    **_headers("vendor, developer, maker, manufacturer, developed by, maintainer, maintained by, built by", "DEVELOPS", False),
    **_headers("uses, technology, technologies, tech stack, stack, tools, built with", "USES", True),
    **_headers("depends on, dependency, dependencies, requires", "DEPENDS_ON", True),
    **_headers("author, authors, written by", "AUTHORED", False),
    **_headers("partner, partners", "PARTNERS_WITH", True),
    **_headers("competitor, competitors, competes with", "COMPETES_WITH", True),
    **_headers("member of, membership", "MEMBER_OF", True),
    **_headers("part of", "PART_OF", True),
    **_headers("successor, replaced by, succeeded by", "SUCCEEDED_BY", True),
    **_headers("predecessor, replaces", "SUCCEEDED_BY", False),
    **_headers("acquired by", "ACQUIRED", False),
    **_headers("acquisitions, acquired", "ACQUIRED", True),
    **_headers("birthplace, place of birth, born in", "BORN_IN", True),
    **_headers("founded, established, year founded, founding date, founding year, founded in", "FOUNDED_ON", True),
    **_headers("born, date of birth, birth date, birthday, dob", "BORN_ON", True),
}
CELL = re.compile(r"\s*([A-Za-z][A-Za-z /-]{0,40}?)\s*:\s+(\S.*?)\s*$")
CELL_SPLIT = re.compile(r"[|;\t]")
LIST_GLUE = re.compile(r"(?:[\s,&/]|\band\b)*")

# ---------- dates ----------
_MONTHS = "january february march april may june july august september october november december".split()
_MONTH = {name[:n]: i for i, name in enumerate(_MONTHS, 1) for n in (3, 4, len(name))}
_M = r"(?:Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|June?|July?|Aug(?:ust)?|Sept?(?:ember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)\.?"
_Y = r"(?:1\d{3}|20\d{2})(?![\d%]|s\b|[.,]\d)"
_DATE = rf"(?:\d{{4}}-\d{{2}}(?:-\d{{2}})?(?!\d)|\d{{1,2}}(?:st|nd|rd|th)?\s+{_M},?\s+{_Y}|{_M}\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+{_Y}|{_M},?\s+{_Y}|{_Y})"
DATE_RE = re.compile(
    rf"(?:\b(?P<prep>since|from|between|in|on|until|till|through)\s+)?(?:(?:early|late|mid|mid-)\s*)?(?<![\w.,$€£-])(?P<a>{_DATE})"
    rf"(?:\s*(?:to|until|till|through|and|-|–|—)\s*(?P<b>{_DATE}|present\b|now\b))?",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class DateSpan:
    start: int  # of the first date itself, without the preposition
    prep: str | None
    first: str
    second: str | None  # end of a range
    bare_year: bool


def iso_date(text: str) -> str | None:
    """ISO year, year-month or date for one date expression, or None."""
    text = text.strip()
    if m := re.fullmatch(r"(\d{4})(?:-(\d{2})(?:-(\d{2}))?)?", text):
        year, month, day = m[1], m[2], m[3]
    else:
        words = re.findall(r"[A-Za-z]+|\d+", text)
        month_no = next((_MONTH[w.lower()] for w in words if w.lower() in _MONTH), None)
        numbers = [w for w in words if w.isdigit()]
        if month_no is None or not numbers or len(numbers[-1]) != 4:
            return None
        year, month, day = numbers[-1], f"{month_no:02}", f"{int(numbers[0]):02}" if len(numbers) > 1 else None
    if month and not 1 <= int(month) <= 12 or day and not 1 <= int(day) <= 31:
        return None
    return "-".join(p for p in (year, month, day) if p)


def find_dates(text: str) -> list[DateSpan]:
    out = []
    for m in DATE_RE.finditer(text):
        first = iso_date(m["a"])
        if first is None:
            continue
        joined = text[m.end("a") : m.start("b")].strip().lower() if m["b"] else None
        prep = m["prep"].lower() if m["prep"] else None
        second = iso_date(m["b"]) if m["b"] else None
        if joined == "and" and prep != "between":  # "in 2019 and 2021" names two dates, not a range
            second = None
        elif m["b"] and second is None:  # "2019-present"
            prep = "since"
        out.append(DateSpan(m.start("a"), prep, first, second, len(m["a"]) == 4))
    return out
