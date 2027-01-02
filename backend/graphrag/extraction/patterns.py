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
    **_each("start, launch", ("FOUNDED", _S, _O), ("DEVELOPS", _S, _O), ("PARTICIPATED_IN", _S, _O)),
    "operate": [("USES", _S, _O), ("USES", _O, "on"), ("USES", _S, "on"), ("LOCATED_IN", _S, "from"), ("LOCATED_IN", _S, "in"),
                ("LOCATED_IN", _S, "at")],
    **_each("read, load, fetch, store, persist, cache, keep, log, record, save, publish, stream, write, export, archive, track",
            ("AUTHORED", _S, _O), ("USES", _S, "from"), ("USES", _S, "in"), ("USES", _S, "to"), ("USES", _O, "in")),
    "come": [("DEVELOPS", "from", _S), ("WORKS_FOR", _S, "from")],
    "arrive": [("WORKS_FOR", _S, "from")],
    "follow": [("SUCCEEDED_BY", _O, _S)],
    **_each("develop, design, maintain, produce, manufacture, make, release, ship, invent, engineer, construct, devise, prototype, program, "
            "code, codevelop, pioneer, unveil, introduce, roll out, bring out, assemble, refine",
            ("DEVELOPS", _S, _O), ("DEVELOPS", "at", _O), ("DEVELOPS", "in", _O)),
    "create": [("DEVELOPS", _S, _O), ("AUTHORED", _S, _O), ("FOUNDED", _S, _O), ("DEVELOPS", "at", _O)],
    "build": [("DEVELOPS", _S, _O), ("DEVELOPS", "at", _O), ("DEPENDS_ON", _O, "on"), ("DEPENDS_ON", _O, "upon"), ("USES", _O, "with"), ("USES", _O, "in")],
    "write": [("AUTHORED", _S, _O), ("AUTHORED", "with", _O), ("DEVELOPS", _S, _O), ("DEVELOPS", "at", _O), ("USES", _O, "in")],
    "implement": [("DEVELOPS", _S, _O), ("USES", _O, "in")],
    **_each("author, publish, compose, pen, cowrite, coauthor, paint", ("AUTHORED", _S, _O), ("AUTHORED", "with", _O), ("DEVELOPS", _S, _O)),
    "take over": [("ACQUIRED", _S, _O), ("SUCCEEDED_BY", "from", _S), ("LEADS", _S, _O)],
    **_each("acquire, buy, purchase, buy out, snap up, absorb", ("ACQUIRED", _S, _O), ("LEADS", _S, _O)),
    "sell": [("ACQUIRED", "to", _O)],
    "own": [("SUBSIDIARY_OF", _O, _S)],
    **_each("lead, head, direct, manage, oversee, chair, head up, colead, captain, command, supervise, coordinate, spearhead, steer, helm, "
            "preside, conduct, cochair", ("LEADS", _S, _O), ("LEADS", _S, "over")),
    "run": [("HEADQUARTERED_IN", _O, "from"), ("LEADS", _S, _O), ("USES", _S, _O), ("USES", _S, "on"), ("USES", _O, "on")],
    "charge": [("LEADS", _O, "with")],
    "work": [("WORKS_FOR", _S, "at"), ("WORKS_FOR", _S, "for"), ("WORKS_FOR", _S, "with"), ("PARTNERS_WITH", _S, "with"),
             ("DEVELOPS", _S, "on"), ("PARTICIPATED_IN", _S, "on")],
    "join": [("WORKS_FOR", _S, _O), ("WORKS_FOR", _S, "from"), ("MEMBER_OF", _S, _O), ("PARTICIPATED_IN", _S, _O)],
    "employ": [("WORKS_FOR", _O, _S), ("WORKS_FOR", _O, "at"), ("USES", _S, _O)],
    **_each("hire, recruit, take on, poach, take back, bring in, rehire", ("WORKS_FOR", _O, _S), ("WORKS_FOR", _O, "from")),
    "move": [("WORKS_FOR", _S, "to"), ("WORKS_FOR", _S, "from"), ("USES", _S, "to")],
    **_each("transfer, return, go, defect, come over", ("WORKS_FOR", _S, "to"), ("WORKS_FOR", _S, "from")),
    **_each("teach, lecture, intern, volunteer, practise, practice, qualify", ("WORKS_FOR", _S, "at"), ("WORKS_FOR", _S, "for")),
    "serve": [("WORKS_FOR", _S, "at"), ("MEMBER_OF", _S, "on")],
    "sit": [("MEMBER_OF", _S, "on"), ("LOCATED_IN", _S, "in"), ("LOCATED_IN", _S, "at"), ("PART_OF", _S, "within")],
    "elect": [("MEMBER_OF", _O, "to")],
    "appoint": [("MEMBER_OF", _O, "to")],
    "represent": [("WORKS_FOR", _S, _O)],
    **_each("leave, quit", ("WORKS_FOR", _S, _O), ("MEMBER_OF", _S, _O), ("WORKS_FOR", _S, "for")),
    **_each("resign, retire, depart, step down", ("WORKS_FOR", _S, "from"), ("WORKS_FOR", _S, "at"), ("WORKS_FOR", _S, _O)),
    "withdraw": [("MEMBER_OF", _S, "from"), ("PARTICIPATED_IN", _S, "from")],
    "pull out": [("MEMBER_OF", _S, "of"), ("PARTICIPATED_IN", _S, "of")],
    "belong": [("MEMBER_OF", _S, "to"), ("PART_OF", _S, "to")],
    "form part": [("PART_OF", _S, "of")],
    "bear": [("BORN_IN", _O, "in"), ("BORN_IN", _O, "at")],
    "base": [("HEADQUARTERED_IN", _O, "in"), ("HEADQUARTERED_IN", _O, "at"), ("LOCATED_IN", _O, "in"), ("LOCATED_IN", _O, "at"), ("DEPENDS_ON", _O, "on")],
    "headquarter": [("HEADQUARTERED_IN", _O, "in"), ("HEADQUARTERED_IN", _O, "at")],
    **_each("locate, situate, station, install, house, build up, site, stage, berth, moor", ("LOCATED_IN", _O, "in"), ("LOCATED_IN", _O, "at"),
            ("LOCATED_IN", _O, "on"), ("LOCATED_IN", _O, "near"), ("USES", _S, _O)),
    **_each("hold, host", ("LOCATED_IN", _O, "in"), ("LOCATED_IN", _O, "at"), ("PARTICIPATED_IN", _S, _O)),
    **_each("organise, organize", ("PARTICIPATED_IN", _S, _O)),
    **_each("take place, occur, happen, lie, stand, reside, open", ("LOCATED_IN", _S, "in"), ("LOCATED_IN", _S, "at"), ("LOCATED_IN", _S, "on")),
    "occupy": [("LOCATED_IN", _S, _O)],
    **_each("use, utilize, utilise, adopt, leverage, reuse, employ, trial, pilot, favour, favor", ("USES", _S, _O), ("WORKS_FOR", _O, _S)),
    "deploy": [("USES", _S, _O), ("USES", _O, "on")],
    **_each("migrate, switch, standardise, standardize, upgrade, convert, change over", ("USES", _S, "to"), ("USES", _O, "to"), ("USES", _S, "on")),
    **_each("equip, fit, outfit, furnish, kit out", ("USES", _O, "with")),
    "power": [("USES", _O, _S)],
    **_each("depend, rely, hinge", ("DEPENDS_ON", _S, "on"), ("DEPENDS_ON", _S, "upon"), ("USES", _S, "on")),
    **_each("require, need", ("DEPENDS_ON", _S, _O), ("USES", _S, _O)),
    **_each("include, contain, comprise, encompass", ("PART_OF", _O, _S)),
    "consist": [("PART_OF", "of", _S)],
    **_each("partner, collaborate, ally, team up, cooperate, join force", ("PARTNERS_WITH", _S, "with"), ("PARTICIPATED_IN", _S, "on")),
    "compete": [("COMPETES_WITH", _S, "with"), ("COMPETES_WITH", _S, "against"), ("PARTICIPATED_IN", _S, "in"), ("PARTICIPATED_IN", _S, "at")],
    "vie": [("COMPETES_WITH", _S, "with")],
    "rival": [("COMPETES_WITH", _S, _O)],
    "succeed": [("SUCCEEDED_BY", _O, _S)],
    **_each("replace, supersede, displace, supplant", ("SUCCEEDED_BY", _O, "with"), ("SUCCEEDED_BY", _O, "by"), ("SUCCEEDED_BY", _O, _S)),
    **_each("participate, take part", ("PARTICIPATED_IN", _S, "in"), ("PARTICIPATED_IN", _S, "at")),
    **_each("speak, present, exhibit, perform, appear, play, race, sing", ("PARTICIPATED_IN", _S, "at"), ("PARTICIPATED_IN", _S, "in")),
    **_each("attend, sponsor, enter, win", ("PARTICIPATED_IN", _S, _O)),
    "contribute": [("PARTICIPATED_IN", _S, "to"), ("DEVELOPS", _S, "to")],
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
REFUSE = {"decline", "refuse", "fail"}
STOP = {"stop", "cease", "quit", "discontinue"}
ENDING = {"withdraw", "pull out", "leave", "quit", "resign", "retire", "depart", "step down", "step", "stop"}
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
ATTITUDE = {"think", "believe", "claim", "doubt", "hope", "suspect", "deny", "guess", "suppose", "allege", "expect", "imagine", "insist", "fear", "wish",
            "seem", "appear", "predict", "assume", "argue", "suggest", "rumor", "rumour", "speculate"}  # fmt: skip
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
    **dict.fromkeys(("ceo", "boss"), [("HAS_CEO", False), ("LEADS", True)]),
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
    **dict.fromkeys(("head", "leader", "lead", "chair", "captain", "commander", "headteacher", "principal", "rector", "provost", "mayor", "conductor", "warden", "chancellor", "president", "skipper", "master", "superintendent", "chief"), [("LEADS", True)]),
    **dict.fromkeys(("manager", "director", "coordinator", "chairman", "chairwoman", "chairperson", "organizer", "organiser"), [("WORKS_FOR", True), ("LEADS", True)]),
    **dict.fromkeys(
        "engineer scientist officer cto cfo coo cio cmo analyst researcher professor consultant employee vp intern editor "
        "trainer instructor tutor organist violinist soprano archivist registrar bursar caretaker ranger agronomist veterinarian vet midwife "
        "paramedic clerk councillor planner surveyor inspector foreman supervisor mechanic welder apprentice volunteer trustee staff "
        "secretary spokesperson spokesman spokeswoman adviser advisor counsel nurse doctor physician surgeon cardiologist teacher "
        "lecturer dean administrator technician programmer specialist strategist accountant lawyer reporter journalist curator "
        "librarian pharmacist fellow postdoc radiologist oncologist chemist biologist pilot treasurer executive".split(),
        [("WORKS_FOR", True)],
    ),
}  # fmt: skip
# "ran its study on Atlas", "teaches with Atlas": a tool, when it is a product or a technology
TASKS = {"run", "perform", "conduct", "do", "carry out", "simulate", "test", "train", "process", "analyse", "analyze", "calculate", "plan",
         "schedule", "edit", "render", "compile", "monitor", "track", "manage", "handle", "print", "map", "model", "record", "measure"}  # fmt: skip
RANKS = {"head", "chief", "senior", "lead", "principal", "assistant", "deputy", "junior", "associate"}
CALLED = {"called", "named", "dubbed", "titled", "entitled", "nicknamed", "christened"}
ASSOCIATIONS = {"federation", "association", "union", "alliance", "league", "society", "council", "guild", "network", "consortium", "club", "pool",
                "congress", "confederation", "forum", "chamber"}  # fmt: skip
MEASURES = {"board", "staff", "management", "piece", "set", "pair", "fleet", "version", "copy", "number", "dozen", "half", "majority", "range", "series", "line", "family", "batch",
            "generation", "kind", "type", "sort", "form", "instance", "release", "edition", "total", "lot", "group", "hundred", "thousand"}  # fmt: skip
QUANTIFIERS = {"all", "some", "most", "each", "both", "many", "several", "none", "any"}
# "the Atlas units": the noun only counts or classes what the name stands for
UNITS = {"unit", "rack", "cell", "machine", "turbine", "robot", "vehicle", "server", "device", "sensor", "system", "instance", "node", "cluster",
         "licence", "license", "module", "controller", "engine", "tool", "kit", "battery", "panel", "bus", "boat", "van", "tablet", "terminal",
         "printer", "camera", "model", "version", "software", "app", "simulator", "solver", "scanner", "pump", "monitor", "reader", "database",
         "platform", "application", "protocol", "package", "product", "technology", "family", "range", "line", "series", "ventilator", "drone",
         "tractor", "crane", "detector", "tag", "collar", "console", "board", "chip", "framework", "library", "queue", "broker", "design",
         "forecast", "interface", "client", "plugin", "dashboard", "portal", "crawler"}  # fmt: skip
# What a predicate says about its ends when only one of them has a fitting type.
FRAME_TYPES = {
    "WORKS_FOR": ("PERSON", "ORGANIZATION"), "HAS_CEO": ("ORGANIZATION", "PERSON"), "FOUNDED": ("PERSON", "ORGANIZATION"),
    "ACQUIRED": ("ORGANIZATION", "ORGANIZATION"), "SUBSIDIARY_OF": ("ORGANIZATION", "ORGANIZATION"), "MEMBER_OF": ("ORGANIZATION", "ORGANIZATION"),
    "PARTNERS_WITH": ("ORGANIZATION", "ORGANIZATION"), "COMPETES_WITH": ("ORGANIZATION", "ORGANIZATION"), "DEVELOPS": ("ORGANIZATION", "PRODUCT"),
    "USES": ("ORGANIZATION", "PRODUCT"), "DEPENDS_ON": ("PRODUCT", "PRODUCT"), "AUTHORED": ("PERSON", "WORK"), "LEADS": ("PERSON", "ORGANIZATION"),
    "BORN_IN": ("PERSON", "LOCATION"), "HEADQUARTERED_IN": ("ORGANIZATION", "LOCATION"), "PARTICIPATED_IN": ("PERSON", "EVENT"),
}  # fmt: skip
ALLIANCES = {"partnership", "alliance", "venture", "collaboration", "agreement", "consortium", "contract"}
ALLYING = {"form", "have", "enter", "sign", "announce", "create", "establish", "launch", "agree", "strike", "set"}
PLURAL = {"both", "they", "their"}
TEAM_HEADING = re.compile(
    r"(?i)(?:(?:our|the|meet the|senior|management|leadership|executive) )*(?:team|people|staff|management|leadership|directors|board|contacts?|who we are|trustees)"
)
AGENT = re.compile(r"\w{3,}(?:er|or|ist|ian|ary|ant|eer|man|woman)")
ROLE_RELATIONS = {"WORKS_FOR", "LEADS"}
DEPUTY = {"vice", "deputy", "assistant", "associate", "junior"}
NOUN_PREPS = {"of", "at", "for", "in", "with", "to"}
PAST_MODIFIERS = {"former", "ex", "previous", "past", "onetime", "erstwhile"}
UNREAL_MODIFIERS = {"future", "next", "incoming", "prospective", "potential", "proposed", "likely", "possible", "aspiring", "alleged",
                    "rumored", "rumoured", "no", "would", "planned", "designate"}  # fmt: skip
SITES = {"headquarters": "HEADQUARTERED_IN", "headquarter": "HEADQUARTERED_IN", "hq": "HEADQUARTERED_IN",
         **dict.fromkeys(("office", "factory", "plant", "campus", "warehouse", "laboratory", "lab", "building", "workshop", "studio", "depot", "branch",
                          "premise", "store", "shop", "yard", "shipyard", "mill", "site", "base", "facility", "farm", "clinic", "brewery", "gallery",
                          "showroom", "centre", "center"), "LOCATED_IN")}  # fmt: skip
SITE_VERBS = {"have", "maintain", "operate", "open", "keep", "establish", "run"}
MOVE_VERBS = {"move", "relocate", "shift", "transfer"}
# "the Kafka platform" / "the Helios team" stand for the entity itself.
GENERIC = {"platform", "database", "framework", "library", "service", "company", "startup", "tool", "system", "engine", "language",
           "project", "software", "cluster", "product", "application", "app", "broker", "server", "firm", "group", "toolkit", "stack",
           "runtime", "api", "package", "vehicle", "robot", "crawler", "drone", "controller", "cell", "model", "device", "machine",
           "sequencer", "viewer", "simulator", "scanner", "camera", "ferry", "ship", "aircraft", "satellite", "truck", "train", "programme", "program", "initiative", "conference"}  # fmt: skip
WORK_NOUNS = {"book", "novel", "paper", "memoir", "album", "report", "essay", "article", "poem", "study", "thesis", "play"}
DEAL_NOUNS = {"acquisition", "purchase", "takeover"}  # "completed its acquisition of X"
DEAL_VERBS = {"complete", "finalise", "finalize", "close", "finish", "make", "announce", "conclude"}
TEAM = {"team"}  # only for organizations and projects

# ---------- coreference ----------
_THINGS = {"PRODUCT", "TECHNOLOGY", "PROJECT"}
COREF_NOUNS = {
    **dict.fromkeys(("company", "firm", "startup", "business", "organization", "organisation", "group", "utility", "agency", "retailer",
                     "manufacturer", "charity", "nonprofit"), {"ORGANIZATION"}),
    **dict.fromkeys(("project", "programme", "program", "initiative"), {"PROJECT"}),
    **dict.fromkeys(("product", "device", "app", "application", "robot", "machine", "vehicle", "ship", "vessel", "boat", "ferry", "drone", "crawler",
                     "sensor", "scanner", "turbine", "battery", "cell", "telescope", "simulator", "game", "tractor", "car", "truck", "aircraft",
                     "satellite", "instrument", "controller", "pump"), {"PRODUCT"}),
    **dict.fromkeys(("system", "tool", "platform", "software", "service", "database", "framework", "library", "protocol", "engine", "language",
                     "solver", "package", "queue"), {"PRODUCT", "TECHNOLOGY"}),
    **dict.fromkeys(("festival", "conference", "summit", "event", "race", "tournament", "competition", "exhibition", "fair"), {"EVENT"}),
    **dict.fromkeys(("book", "novel", "paper", "album", "film", "play", "poem"), {"WORK"}),
    **dict.fromkeys(("array", "scheme", "pilot", "demonstrator", "trial"), {"PROJECT"}),
    **dict.fromkeys(("hospital", "university", "school", "college", "museum", "club", "trust", "council", "authority", "foundation", "institute",
                     "team", "society", "association", "charity", "brewery", "cooperative", "board", "port", "clinic", "theatre", "orchestra", "union",
                     "operator", "publisher", "airline", "winery", "studio", "gallery", "shipyard", "yard", "dairy", "farm", "practice", "hospice", "consultancy",
                     "carrier", "builder", "maker", "provider", "developer", "insurer", "lender", "band", "newspaper", "network", "regulator",
                     "watchdog", "consortium", "ensemble", "choir", "surgery", "nursery", "shop", "restaurant", "hotel", "vineyard", "distillery", "bank", "ministry", "department", "committee", "agency"), {"ORGANIZATION"}),
}  # fmt: skip
ORG_NOUNS = {noun for noun, types in COREF_NOUNS.items() if types == {"ORGANIZATION"}} | {"team", "outfit", "house", "brewery"}
VAGUE_NOUNS = {
    "product",
    "device",
    "machine",
    "system",
    "tool",
    "software",
    "technology",
    "platform",
    "service",
    "company",
    "firm",
    "business",
    "organization",
    "organisation",
    "group",
    "operator",
    "startup",
}  # fit most things
KIND_NOUNS = (COREF_NOUNS.keys() | UNITS) - VAGUE_NOUNS - MEASURES - {"model", "version", "design", "unit"}
COREF_PRONOUNS = {
    **dict.fromkeys(("he", "she", "him", "her", "his"), {"PERSON"}),
    "i": {"PERSON"},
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

# Between a person and an organization: ' (', ', chief engineer, ', ' – head of sales, '
AFFILIATION = re.compile(r"\s*(?:(?P<open>\()|[,–—:-]\s|\n)\s*(?:(?P<job>[A-Za-z][A-Za-z -]{1,45}),\s+(?:the\s+)?)?(?<=[(\s])")
UNLINKED = {"unrelated", "unconnected", "unaffiliated"}
TENURE = {"year", "month", "spell", "stint", "time", "career", "decade", "week", "term"}
LINK_NOUNS = {"connection", "link", "relation", "relationship", "affiliation", "tie", "association", "partnership"}
# "hydrologist", "statistician": a job, although no list can name them all
PROFESSION = re.compile(
    r"\w+(?:ologist|ographer|onomist|onomer|trician|tician|sician|nician|anist|inist|urist|ralist|metrist|botanist)"
)
CLOCK = re.compile(r"\d{1,2}[:.]\d{2}\b")
ON_STAGE = {
    "lead",
    "chair",
    "present",
    "host",
    "moderate",
    "give",
    "deliver",
    "join",
    "run",
    "introduce",
    "open",
    "close",
    "speak",
    "teach",
    "talk",
}
STAYED_AWAY = re.compile(
    r"\b(?:declined|withdrew|has withdrawn|pulled out|cannot (?:be with us|attend|join us)|is unable to (?:attend|join))\b"
)
ABSENT = {"withdrew", "withdrawn", "cancelled", "canceled", "declined", "replaced", "absent", "instead", "invited", "unable"}
BORN = re.compile(r" \((?:born|b\.)(?: on)?[\w ,]{0,25}? in ")
DATED = re.compile(r" \((?P<what>born|b\.|founded|established|est\.|formed)(?: in| on)? (?P<date>[\w ,]{4,20}?)(?= in |\)|,|;)")
# A whole sentence that denies the one before.
DENIAL = re.compile(
    r"(?:but |in fact,? |actually,? )?(?:(?:i|we|it|he|she|they|that|this|the \w+|neither) (?:do|does|did|is|was|has|have|are|were)(?: not|n['’]t)"
    r"(?: (?:true|so|right|correct|the case|accurate))?|(?:that|this|it|the (?:claim|story|report|rumou?r)) (?:is|was) (?:false|untrue|wrong|incorrect|a myth|"
    r"nonsense|not true)(?: then and it is wrong now)?)\s*[.!]?",
    re.IGNORECASE,
)
NO = re.compile(r"No[.,!]", re.IGNORECASE)

# ---------- table rows ----------
SUBJECT_HEADERS = frozenset(
    "name|company|organization|organisation|product|project|person|employee|system|service|tool|library|event|title|book|application|component|"
    "technology|institution|hospital|team member|company name|product name|project name|full name|city|entity|site|facility|installation|programme|"
    "program|initiative|ship|vessel|vehicle|aircraft|team|club|school|department|station|member|participant|speaker|artist|player|work|building|"
    "module|package|app|platform|device|machine|attendee|who".split("|")
)
FACT_HEADERS = frozenset({"fact", "field", "attribute", "item", "key", "property", "detail", "what", "topic"})
ROLE_HEADERS = {"role", "title", "position", "job title", "job", "function", "post"}
# A job title that, alone, means leading the organization in the next cell.
HEAD_OF_ORGANIZATION = re.compile(
    r"(?i)(?:executive |managing |general |founding |acting |interim |artistic |musical )?director|director[- ]general|(?:general )?manager|president|principal|"
    r"(?:vice[- ])?chancellor|rector|provost|dean|chair(?:man|woman|person)?|head|head ?teacher|commander|captain|mayor|leader|harbour ?master"
)

HEADERS: dict[str, list[tuple[str, bool]]] = {}


def _headers(words: str, *candidates: tuple[str, bool]) -> None:
    """Column header -> candidates (relation, the record's subject is the source?); the first that fits the types wins."""
    for w in words.split(","):
        HEADERS[w.strip()] = list(candidates)


_headers("ceo, chief executive, chief executive officer", ("HAS_CEO", True))
_headers("founder, founders, founded by, cofounder, co-founder, co-founders", ("FOUNDED", False))
_headers("headquarters, hq, head office, headquartered in", ("HEADQUARTERED_IN", True))
_headers("location, city, country, located in, venue, place, region, home port, port, base, town, where", ("LOCATED_IN", True))
_headers("parent, parent company, owned by, subsidiary of", ("SUBSIDIARY_OF", True))
_headers("owner", ("SUBSIDIARY_OF", True), ("LEADS", False))
_headers("subsidiary, subsidiaries", ("SUBSIDIARY_OF", False))
_headers(
    "employer, company, organization, organisation, works for, affiliation, institution, firm",
    ("WORKS_FOR", True),
    ("PART_OF", True),
)
_headers("department, team, division, group, unit", ("WORKS_FOR", True), ("PART_OF", True))
_headers("representative, contact, contact person, delegate, staff, employees", ("WORKS_FOR", False))
_headers(
    "lead, leader, project lead, team lead, manager, project manager, head, led by, director, chair, captain, coach, principal, "
    "head teacher, headteacher, conductor, coordinator, skipper, maintainer lead",
    ("LEADS", False),
)
_headers(
    "vendor, developer, maker, manufacturer, developed by, maintainer, maintainers, maintained by, built by, builder, made by, creator, "
    "designer",
    ("DEVELOPS", False),
)
_headers(
    "uses, technology, technologies, tech stack, stack, tools, built with, model, equipment, hardware, software, platform, system, systems, "
    "database, language, framework, machine, machines, device, runs on",
    ("USES", True),
)
_headers("operator, operated by, user, users, used by, customer, run by", ("USES", False))
_headers("depends on, dependency, dependencies, requires, required, needs", ("DEPENDS_ON", True), ("USES", True))
_headers("requirements, prerequisites", ("DEPENDS_ON", True))
_headers("author, authors, written by, writer, composer", ("AUTHORED", False))
_headers("partner, partners", ("PARTNERS_WITH", True), ("PARTICIPATED_IN", False))
_headers("competitor, competitors, competes with, rival, rivals", ("COMPETES_WITH", True))
_headers("member of, membership", ("MEMBER_OF", True))
_headers("members", ("MEMBER_OF", False))
_headers("part of, belongs to", ("PART_OF", True))
_headers("successor, replaced by, succeeded by", ("SUCCEEDED_BY", True))
_headers("predecessor, replaces", ("SUCCEEDED_BY", False))
_headers("acquired by", ("ACQUIRED", False))
_headers("acquisitions, acquired", ("ACQUIRED", True))
_headers("birthplace, place of birth, born in", ("BORN_IN", True))
_headers("founded, established, year founded, founding date, founding year, founded in", ("FOUNDED_ON", True))
_headers("born, date of birth, birth date, birthday, dob", ("BORN_ON", True))
_headers(
    "organiser, organizer, host, sponsor, sponsors, participants, speaker, speakers, attendees, hosted by, organised by",
    ("PARTICIPATED_IN", False),
)
_headers("project, projects, event, events", ("PARTICIPATED_IN", True))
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
