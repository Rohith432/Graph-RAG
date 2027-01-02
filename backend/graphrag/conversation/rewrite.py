"""Turn a follow-up message into a question that can be searched on its own.

History explains what a message means and nothing more: the rewrite is used for retrieval, and every name it adds is one that
the reader can see now. When a reference stays unclear the result is a short question to the user, not a guess."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from itertools import pairwise
from typing import Any

from .. import prompts
from ..config import Settings
from ..generation.chain import kinds_of, wants_list
from ..generation.evidence import gives_orders
from ..generation.llm_generator import fenced, neutral
from ..generation.statements import expresses, intents_of
from ..generation.text import terms
from ..interfaces import LLM, GraphStore, Retriever
from ..models import Answer, Entity, Intent, Principal, RetrievalResult, Rewrite, Turn, UserFact
from ..retrieval.linking import NameIndex
from ..retrieval.text import STOPWORDS, normalise, tokens

log = logging.getLogger(__name__)

MAX_FOCUS = 8
MAX_OPTIONS = 3  # names in one clarifying question
MAX_GROUP = 4  # names that "they" may stand for
MAX_CONTEXT = 300  # characters of an earlier question that may be added
CLEAR_LEAD = 8  # times as many mentions as the next candidate: then a shared first word is no tie
MAX_LLM_TURN = 600  # characters of each earlier question and answer shown to a model

Types = frozenset[str]
PERSON, ORG, PLACE = frozenset({"PERSON"}), frozenset({"ORGANIZATION"}), frozenset({"LOCATION"})
MADE = frozenset({"PRODUCT", "TECHNOLOGY", "PROJECT"})  # extraction mixes these three up
THING = ORG | MADE | {"EVENT", "WORK"}
PART_NAMED = ORG | {"EVENT"}  # "the Trust" for the Harbour Trust; a product line or a place is not shortened like this
_PLAIN_PARTS = frozenset("the group company ltd inc plc corp limited systems services new old north south east west".split())
VAGUE = PLACE | {"CONCEPT"}  # "it" is rarely a place or an idea when something more definite was named

NOUNS: dict[str, Types] = {
    **dict.fromkeys(
        "company firm business organisation organization supplier vendor startup employer bank agency".split(),
        ORG,
    ),
    **dict.fromkeys("person man woman guy lady".split(), PERSON),
    **dict.fromkeys("city town country place region location".split(), PLACE),
    **dict.fromkeys("project programme program initiative".split(), frozenset({"PROJECT"})),
    **dict.fromkeys("product tool app application device system platform software technology framework database".split(), MADE),
    **dict.fromkeys("event conference summit forum".split(), frozenset({"EVENT"})),
    **dict.fromkeys("book report paper article study handbook".split(), frozenset({"WORK"})),
}
_PLURALS = {n[:-1] + "ies" if n.endswith("y") and n != "guy" else n + "s": n for n in NOUNS} | {"people": "person"}
NOUN_WORDS = "|".join(sorted([*NOUNS, *_PLURALS], key=len, reverse=True))
# Words that say what kind of thing is meant: only an organisation has a CEO, only a person was born.
_HINTS: list[tuple[Types, re.Pattern[str]]] = [
    (PERSON, re.compile(r"\b(?:born|stud(?:y|ied)|hired|career|education|salary|job)\b", re.I)),
    (ORG, re.compile(
        r"\b(?:c[eftoi]o|based|chief \w+|founders?|founded|chair(?:man|woman|person)?|employees|staff|headcount|headquarter(?:s|ed)|hq"
        r"|head (?:office|of \w+)|offices?|revenue|turnover|profits?|subsidiar(?:y|ies)|competitors?|customers|clients"
        r"|shareholders|investors)\b", re.I)),
    (frozenset({"EVENT"}), re.compile(r"\b(?:held|attend(?:ed|ees)?|took place|venue)\b", re.I)),
    (frozenset({"PROJECT"}), re.compile(r"\b(?:deadline|milestones?|budget|scope|sponsor)\b", re.I)),
    (MADE | {"WORK"}, re.compile(r"\b(?:com(?:e|es|ing) out|came out)\b", re.I)),
    (MADE, re.compile(r"\b(?:price|costs?|versions?|releas(?:e|ed)|licen[cs]e|open[- ]source|launched)\b", re.I)),
]  # fmt: skip

_ORDINALS = {"first": 0, "1st": 0, "former": 0, "second": 1, "2nd": 1, "latter": 1, "third": 2, "3rd": 2, "fourth": 3,
             "fifth": 4, "last": -1}  # fmt: skip
_ORDINAL = re.compile(
    rf"\bthe (?P<ord>{'|'.join(_ORDINALS)}|other)(?: (?P<noun>one|{NOUN_WORDS})\b(?! (?:to|that|which|of|in)\b)"
    r"|(?=['’]s\b|\s*[?.!,]|\s*$|\s+(?:is|was|do|does|did|has|cost|based)\b))",
    re.I,
)
# "the company that bought X" and "the company in Leeds" explain themselves; "that company in Leeds" points back.
_NOUN_PHRASE = re.compile(
    rf"\b(?:(?:this|that|these|those|the same|said)(?: [\w-]+)??|the) (?P<noun>{NOUN_WORDS})\b", re.I
)  # fmt: skip
_POINTER = re.compile(rf"\b(?:this|that|these|those|the other) (?:ones?|{NOUN_WORDS})\b", re.I)
_DESCRIBED = re.compile(r"\s+(?:that|which|who|whose|where|called|named|behind|of|in|with|from|for)\b", re.I)
_OBJECT_HER = r"(?:to|in|at|from|with|about|for|on|and|or|by|before|after|when|now|first|as)\b"
_PRONOUN = re.compile(
    rf"\b(?:(?P<person>he|she|him|himself|herself|hers|his|her)|(?P<thing>its|itself|it)|(?P<group>they|them|their|theirs|both|(?:the|these|those) two(?= (?:do|does|is|are|was|were|has|have|did)\b|[?.!,]|$))"
    rf"|(?P<place>there))\b(?P<are>['’]re\b)?(?P<owns>(?=\s+(?!{_OBJECT_HER})\w))?",
    re.I,
)
_POSSESSIVE = frozenset({"his", "her", "its", "their", "hers", "theirs"})
_EXPLETIVE_IT = re.compile(r"(?:\s+(?:is|was))?\s+(?:true|possible|likely|necessary|correct|raining)\b", re.I)
_EXPLETIVE_THERE = re.compile(r"\b(?:is|are|was|were|will|has|have)\s+$", re.I)
_THERE_BE = re.compile(r"\s+(?:is|are|was|were|will|has|have|a|an|any|be)\b", re.I)
# "after that", "why is this", "that happened when?": a statement or a whole answer is meant, not one named thing.
_BARE = re.compile(
    r"\b(?:this|that|these|those)(?=\s*(?:[?.!,]|$))|^(?:this|that|these|those)(?= (?:is|was|are|were|does|did|has)\b)"
    r"|(?<=\bdoes )(?:this|that)(?= (?:mean|matter|affect|work|include|cost|apply|happen|change)\b)",
    re.I,
)
# A clause boundary: a pronoun after it may refer to a name before it in the same message.
_CLAUSE = re.compile(r"[,;:.?!]|\b(?:and|or|but|when|while|if|because|before|after|since|that|who|which|than)\b", re.I)

_LEAD = r"^(?:(?:and|but|so|ok|okay|no|sorry|actually|also|then)\b[,\s]*)*"
_MORE = re.compile(
    _LEAD + r"(?:(?:please )?(?:can|could) you )?(?:(?:tell me|say|give me)?\s*(?:some |a bit )?more(?: details?| info(?:rmation)?)?"
    r"(?: (?:about|on) (?:this|that))?|(?:give me )?details|go on|continue|elaborate(?: on (?:this|that))?"
    r"|explain(?: (?:this|that|it))?(?: (?:in more detail|further|more))?|are you sure|really)(?: please)?$",
    re.I,
)  # fmt: skip
_BARE_WH = re.compile(
    _LEAD + r"(?P<wh>why(?: not)?|how(?: come| so)?|since when|when|where|who|for how long|how (?:much|many|long))"
    r"(?: (?:is|was) (?:this|that|it))?$",
    re.I,
)  # fmt: skip
_CUE = re.compile(
    _LEAD + r"(?:(?:what|how) about|(?:i )?mean(?:t)?|(?:the )?same (?:question )?(?:for|with))\s+(?P<rest>.+)$", re.I
)
_VERBISH = frozenset(
    """is are was were do does did has have had can could will would should who what when where why how which whose tell show
    list compare describe explain give summarise summarize find""".split()
)
_PREPOSITION = re.compile(r"^(?P<prep>in|for|at|on|during|by|with|from|to|since|until)\s+(?P<rest>.+)$", re.I)
_MONTH = "January|February|March|April|May|June|July|August|September|October|November|December"
_TIME = (
    rf"(?:(?:early|mid|late)[ -]|(?:Q[1-4]|(?:\d{{1,2}} )?(?:{_MONTH})|spring|summer|autumn|winter) )?\b(?:19|20)\d\d\b"
    rf"|\b(?:last|this|next) (?:year|quarter|month|week)\b|\b(?:{_MONTH})\b|\btoday\b|\byesterday\b"
)
_DATED = re.compile(rf"\s+(?:in|from|of) (?:{_TIME})", re.I)
_IS_TIME = re.compile(rf"^(?:{_TIME})$", re.I)
_AUX = re.compile(r"\b(?:do|does|did|is|are|was|were|has|have|had|can|could|will|would|should)\b", re.I)
_WH = re.compile(r"^(?:what|when|where|why|how|who|whom|which)\b", re.I)
_SEEKS_A_THING = re.compile(
    r"^(?:(?:and|but|so|ok|now)\b[,\s]*)*(?:what (?:do|does|did|has|have|had|can|will)\b"
    r"|(?:which|what) (?!of\b|is\b|are\b|was\b|were\b|year|month|day|date|city|country|town|place|person|company|firm)[a-z-]+ )",
    re.I,
)
_ABOUT = frozenset("compare overview summary summarise summarize know info information details introduce more".split())
_CLARIFYING = re.compile(r"^(?:Do you mean .+|Which \w+ do you mean|Who do you mean|What do you mean by .+)\?$")
# "Which companies did X buy?" - "How many are there?": the same list again, as a count.
_COUNT_BACK = re.compile(
    r"(?:^|[\s,;:–-])(?:how many(?: of (?:them|these|those))?(?: (?:are|were) (?:there|they|these|those|that))?(?: (?:in total|altogether|in all))?"
    r"|(?:and |so )?how many (?:is|was) (?:that|it)(?: (?:in total|altogether|in all))?|count (?:them|these|those)(?: (?:all|up))?)$",
    re.I,
)
# The other way round: "How many sites are retired?" - "Which ones?"
_WHICH_ONES = re.compile(
    _LEAD
    + r"(?:which(?: ones?)?(?: (?:are|were) (?:they|those|these))?|(?:who|what) are they|(?:please )?(?:list|name) them(?: all)?|what are their names)$",
    re.I,
)
_COUNTED = re.compile(_LEAD + r"how many (?P<what>.+)$", re.I)
_LIST_REQUEST = re.compile(
    r"^(?:(?:please|can you|could you|now)\s+)*(?:list|name|enumerate|(?:show|give|tell|find)(?: me)?)\s+(?:(?:all|every|each|of|the|a list of)\s+)*",
    re.I,
)
_PLURAL = r"[a-z][\w-]*[^\Wsui]s|people|children|staff"
# "the turbines at Alder Bay": several things that are no entity, named by way of one that is.
_GROUP_PHRASE = re.compile(
    rf"\b(?:the |these |those )?(?P<noun>(?:[a-z][\w-]* )?(?:{_PLURAL})) (?:at|in|of|on|from|by|for|made by|used by) (?:the )?$"
)
_SAME_NOUN = re.compile(r"\b(?P<the>the|that|this|those|these) (?P<noun>(?:[a-z][\w-]* )?[a-z][\w-]+)\b")
_QUOTE = re.compile(r"“[^”]*”?")
_SOURCE_LINE = re.compile(r"\bSource: [^\n]*")  # a document title in an answer is not what was answered

_DESCRIBED_ONE = re.compile(
    _LEAD
    + r"(?:i mean(?:t)? )?the (?:one|person|man|woman|company|other one) (?P<which>(?:who|that|which|at|in|from|with|of)\b.+)$",
    re.I,
)
_I_MEAN = re.compile(r"\bi mean(?:t)?\b", re.I)
_DEFINITE = re.compile(r"\b(?:the|this|that|these|those) (?!same\b)[a-z]", re.I)
_ABOUT_ALL = re.compile(r"\b(?:documents?|files?|corpus|collection|uploads?|overall|themes?|topics?)\b", re.I)
_TWO = re.compile(r"\b(?:two|both)\b", re.I)
_KIND_OF_ONE = re.compile(r"(?:the )?(?P<which>[\w-]+(?: [\w-]+)?) (?:one|company|firm|person|man|woman)$", re.I)
_ONLY_LISTED = re.compile(r"^[\s,;&]*(?:and|or|as well as|plus)?\s*(?:the|both)?\s*$", re.I)
_CAPITALISED = re.compile(r"[A-Z0-9][\w&+#-]*(?:\s+(?:&\s+)?[A-Z0-9][\w&+#-]*)*")

# ---------- what the user told us about themselves ----------
_SLOT_NOUNS = {
    "company": "company|employer|firm|organisation|organization|workplace|business",
    "team": "team|department|group",
    "project": "project",
    "role": "role|job title|job|title|position",
    "city": "city|town|hometown|location",
}
_SLOT = {word: slot for slot, words in _SLOT_NOUNS.items() for word in words.split("|")}
_MINE = re.compile(rf"\b(?:my|our) (?P<slot>{'|'.join(sorted(_SLOT, key=len, reverse=True))})\b", re.I)
_VALUE = r"(?P<value>[^.;,!?\n]+)"
_FACTS: list[tuple[str | None, re.Pattern[str]]] = [
    (None, re.compile(rf"\b(?:my|our) (?P<slot>{'|'.join(sorted(_SLOT, key=len, reverse=True))}) is (?:called |named )?{_VALUE}", re.I)),
    ("team", re.compile(r"\bI(?: am|['’]m| work) (?:on|in) the (?P<value>[^.;,!?\n]+?) (?:team|department)\b", re.I)),
    ("company", re.compile(rf"\bI(?: am|['’]m)? (?:work(?:ing)?|employed) (?:at|for|by) {_VALUE}", re.I)),
    ("project", re.compile(rf"\bI(?: am|['’]m)? work(?:ing)? on {_VALUE}", re.I)),
    ("city", re.compile(rf"\bI(?: am|['’]m)? (?:live|living|based) in {_VALUE}", re.I)),
    ("role", re.compile(rf"\bI work as (?:an? |the )?{_VALUE}", re.I)),
]  # fmt: skip
_VALUE_ENDS = re.compile(r"\s+(?:and|but|as|in|so|now|since|where|which|who|because)\s+(?![A-Z])")
_ROLE = re.compile(r"(?:an? |the )?(?P<role>[a-z]+(?:[ -][a-z]+){0,3})$", re.I)


def _slots(facts: list[UserFact]) -> dict[str, tuple[str, str]]:
    """slot -> (value, fact id); the newest fact wins. Only a short name or job title is ever taken out of a fact."""
    out: dict[str, tuple[str, str]] = {}
    for fact in sorted(facts, key=lambda f: f.created_at):
        if gives_orders(fact.text):
            continue
        for slot, pattern in _FACTS:
            m = pattern.search(fact.text)
            if not m:
                continue
            key = slot or _SLOT[m["slot"].lower()]
            value = _VALUE_ENDS.split(m["value"].strip(), maxsplit=1)[0].strip(" \"'“”")
            if key == "role":
                role = _ROLE.match(value)
                value = role["role"] if role else ""
            elif not all(w[0].isupper() or w[0].isdigit() or w in ("of", "the", "and", "&") for w in value.split()):
                value = value.title() if len(value.split()) == 1 else ""
            if value and len(value) <= 60 and len(value.split()) <= 6:
                out[key] = (value, fact.id)
            break
    return out


def rests_on_pronoun(message: str) -> bool:
    """'How much did they pay for it?' names nothing at all; 'Is she the CEO of Acme?' does."""
    named = any(m.start() and m[0] != "I" for m in _CAPITALISED.finditer(message))
    return not named and any(m["thing"] or m["group"] or m["person"] for m in _PRONOUN.finditer(message))


def _sought(question: str) -> Types | None:
    """Kinds of thing that the answer to this question is."""
    if re.search(r"\bwho(?:m|se)?\b", question, re.I):
        return PERSON | ORG
    if re.search(r"\bwhere\b", question, re.I):
        return PLACE
    head = re.search(r"\b(?:which|what|list|name)\s+((?:[a-z-]+\s+){0,3}[a-z-]+)", question)
    return kinds_of(re.split(r"\b(?:is|are|was|were|does|do|did|has|have|had|that|of|at|in|by)\b", head[1])[0]) if head else None


def _words(text: str) -> str:
    return f" {' '.join(t.norm for t in tokens(text))} "


class _Names(NameIndex):
    """The names one reader can see, and all of them as one searchable text."""

    def __init__(self, entities: dict[str, Entity], graph: GraphStore, groups: frozenset[str]):
        super().__init__(entities)
        self._graph, self._groups = graph, groups
        self.surnames: dict[str, list[Entity]] = {}
        self._main: dict[str, Entity] = {}
        for e in entities.values():
            if e.type == "PERSON" and len(e.name.split()) > 1:
                self.surnames.setdefault(e.name.split()[-1].casefold(), []).append(e)
            known = self._main.get(e.name.casefold())
            if known is None or (e.mention_count, e.id) > (known.mention_count, known.id):
                self._main[e.name.casefold()] = e
        for surname, people in self.surnames.items():  # "T. Lee" is no third person beside Tom Lee and Ann Lee
            first = [e.name.split()[0].rstrip(".").casefold() for e in people]
            self.surnames[surname] = [
                e for e, f in zip(people, first, strict=True) if len(f) > 1 or not any(o != f and o[0] == f for o in first)
            ]
        # "Meridian" may have become an entity of its own beside "Meridian Power Group".
        self.longer: dict[str, list[Entity]] = {}
        for e in entities.values():
            words = e.name.split()
            if len(words) > 1 and e.type in PART_NAMED:
                for word in {words[0].casefold(), words[-1].casefold()} - _PLAIN_PARTS:
                    self.longer.setdefault(word, []).append(e)
        self.all_names = "|".join(_words(n) for e in entities.values() for n in (e.name, *e.aliases))

    def main(self, entity: Entity) -> Entity:
        """One name can be two entities when extraction typed it in two ways; the one seen more often is the real one."""
        known = self._main.get(entity.name.casefold(), entity)
        return self.full(known.name) or known if entity.type in PART_NAMED else known

    def full(self, word: str) -> Entity | None:
        """The one longer name that this word stands for; None when there is none or when several are as likely."""
        ranked = sorted(self.longer.get(word.casefold(), []), key=lambda e: (-e.mention_count, e.id))
        if not ranked or (len(ranked) > 1 and ranked[0].mention_count < CLEAR_LEAD * ranked[1].mention_count):
            return None
        return ranked[0]

    def neighbours(self, entity_id: str) -> set[str]:
        facts = self._graph.assertions(self._groups, entity_ids={entity_id}, with_evidence=False)
        return {i for a in facts for i in (a.subject_id, a.object_id) if i and i != entity_id}

    def said_about(self, entity_id: str) -> set[str]:
        """Words around an entity in the documents, to recognise it by a description."""
        facts = self._graph.assertions(self._groups, entity_ids={entity_id})
        texts = [s for a in facts for s in (a.subject, a.object, a.raw_predicate, a.role or "", *(e.quote for e in a.evidence))]
        texts += [m["context"] for m in self._graph.mentions(entity_id, self._groups)]
        return {t for s in texts for t in terms(s)}


class _NoEmbedding:
    """NameIndex falls back to embeddings only for a semantic embedder; a rewrite needs the names as written."""

    semantic = False


@dataclass
class _Mention:
    entity: Entity
    start: int
    end: int


@dataclass
class _Reference:
    """Words in the message that point to something named earlier."""

    start: int
    end: int
    text: str
    wanted: list[Types]  # best first
    kind: str  # person, thing, group, place, noun, ordinal
    owns: bool = False
    are: bool = False  # "they're"
    position: str = ""  # of an ordinal
    noun: str = ""
    hints: int = 0  # how many of `wanted` come from _HINTS


class _Unclear(Exception):
    """Carries the question to ask the user, and the names it offers."""

    def __init__(self, question: str, options: list[str] | None = None):
        super().__init__(question)
        self.options = options or []


class _NoReferent(Exception):
    """The reference points at something that is not a visible entity, or only perhaps at `likely`: the message keeps its words and
    gets these names, or else the previous question, as context."""

    def __init__(self, likely: list[str] | None = None):
        super().__init__()
        self.likely = likely or []


@dataclass
class _Past:
    """An earlier question turn, with the names in it that the reader can see now."""

    text: str  # its standalone question
    asked: list[_Mention]
    answered: list[_Mention]  # given by the answer, and not named by the question
    quoted: list[_Mention]  # named only in passages that the answer quotes: background, never what "it" means
    answer: str
    parallel: bool  # `answered` has positions in `answer`
    stray_name: bool  # the question names something unknown, so an older topic is not what "it" means
    opaque: bool  # a complete question about something that is no entity

    @property
    def seeks_a_thing(self) -> bool:
        """'What does X sell?', 'Which database does X use?': "it" can be the thing asked for, even when no name was found for it."""
        return bool(_SEEKS_A_THING.match(self.text)) and not self.about and not wants_list(self.text)

    @property
    def about(self) -> bool:
        """'Who is X?', 'Compare X and Y': the question's own subject stays the subject."""
        rest = self.text
        for m in sorted(self.asked, key=lambda m: -m.start):
            rest = rest[: m.start] + " " + rest[m.end :]
        return bool(self.asked) and all(t.norm in STOPWORDS or t.norm in _ABOUT for t in tokens(rest))

    def tiers(self, single: bool = False) -> list[list[_Mention]]:
        """The answer itself, then the topic, then what the answer mentions besides."""
        sought = _sought(self.text)
        given = [m for m in self.answered if sought is None or m.entity.type in sought]
        besides = [m for m in self.answered if m not in given]
        if self.about or (single and wants_list(self.text)):  # "it" is not one item of a list
            return [self.asked, self.answered]
        if single and given and re.search(r"\bwho\b", self.text, re.I):
            # "Who uses Birch?" - "Acme does.": "it" is Birch. Between two firms, it is the one just given.
            fits = THING if any(m.entity.type in THING for m in self.asked) else frozenset()
            if fits and not any(m.entity.type in ORG for m in self.asked if m.entity.type in fits):
                return [self.asked, given, besides]
        return [given, self.asked, besides]

    def equals(self, fit: list[_Mention]) -> list[_Mention]:
        """Those as good as the first: every name in a question, but in an answer only names listed with the first one or
        stated separately. Others in its sentence are details."""
        first, out = fit[0], fit[:1]
        if not self.parallel or first not in self.answered:
            return fit
        cuts = [m.end() for m in re.finditer(r"[.!?;]\s|\n", self.answer)]

        def sentence(m: _Mention) -> tuple[int, int]:
            return max((c for c in cuts if c <= m.start), default=0), min(
                (c for c in cuts if c > m.start), default=len(self.answer)
            )

        for m in fit[1:]:
            if sentence(m) == sentence(first):
                if _ONLY_LISTED.match(self.answer[out[-1].end : m.start]):
                    out.append(m)
            elif self.answer[first.start : first.end] not in self.answer[slice(*sentence(m))]:
                out.append(m)
        return out


def _written(entity: Entity, text: str) -> str:
    """The name as the conversation has it: a firm that was renamed keeps the name the user knows. A short form is completed."""
    for name in sorted((entity.name, *entity.aliases), key=len, reverse=True):
        if len(name.split()) > 1 and name != entity.name and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text):
            return entity.name if entity.name in text else name
    return entity.name


def _replace(text: str, start: int, end: int, new: str) -> str:
    return text[:start] + new + text[end:]


def _joined(names: list[str], word: str = "and") -> str:
    return names[0] if len(names) == 1 else f"{', '.join(names[:-1])} {word} {names[-1]}"


def _two_pointers(text: str) -> str | None:
    """ "that company and that one": the last of several pointing phrases, when they cannot all mean the same thing."""
    found = [m[0].lower() for m in _POINTER.finditer(text)]
    return found[-1] if len(found) > 1 and re.search(r"\b(?:one|ones)\b", " ".join(found)) else None


def _end(text: str) -> str:
    return text.rstrip(" ?.!")


def _ask_which(options: list[Entity]) -> _Unclear:
    names = list(dict.fromkeys(e.name for e in options))[:MAX_OPTIONS]
    return _Unclear(f"Do you mean {_joined(names, 'or')}?", names)


def _correction(message: str) -> str:
    """'Sorry, I meant the Brineback' -> 'Brineback'."""
    text = _end(re.sub(_LEAD + r"(?:i mean(?:t)?\b[,\s]*)?(?:the (?=(?-i:[A-Z0-9])))?", "", message.strip(), flags=re.I))
    return re.sub(r"[,\s]+(?:i mean(?:t)?|please|that is|of course)$", "", text, flags=re.I)


class _Resolver:
    """The offline method for one message."""

    def __init__(self, index: _Names, turns: list[Turn], limit: int, pinned: Entity | None = None):
        self.index, self.limit, self.pinned = index, limit, pinned
        self.turns = [t for t in turns if t.intent.gate == "question"][-limit:] if limit > 0 else []
        # A turn that only asked the user back adds no topic.
        before = [[], *(t.focus for t in turns)][-len(self.turns) - 1 : -1] if self.turns else []
        self.past = [
            self._past(t, old) for t, old in reversed(list(zip(self.turns, before, strict=True))) if not self._asked_back(t)
        ]

    @staticmethod
    def _asked_back(t: Turn) -> bool:
        return bool(t.answer and _CLARIFYING.match(t.answer.text))

    # ---------- names ----------
    def names(self, text: str, *, typed: bool = False) -> list[_Mention]:
        """Visible entities in the order they are named. Close spellings count only in what the user typed with a capital."""
        found: list[_Mention] = []
        links = self.index.link(text, _NoEmbedding(), None, 50)
        for link in links:
            part = link.matched_text
            if (
                (link.method == "fuzzy" and not (typed and part[:1].isupper()))
                or part.lower() in NOUNS
                or part.lower() in _PLURALS
            ):
                continue
            at = re.search(rf"(?<!\w){re.escape(part)}(?!\w)", text)
            entity = self.index.main(link.entity)
            if at and not any(at.start() < m.end and m.start < at.end() for m in found):
                found.append(_Mention(entity, at.start(), at.end()))
        return sorted(found, key=lambda m: m.start)

    @staticmethod
    def _unknown_name(text: str, known: list[_Mention]) -> re.Match[str] | None:
        """A capitalised word inside the sentence that is no visible entity."""
        for m in _CAPITALISED.finditer(text):
            inside = any(k.start < m.end() and m.start() < k.end for k in known)
            ordinary = m[0] == "I" or _IS_TIME.match(m[0]) or any(hint.fullmatch(m[0]) for _, hint in _HINTS)  # "the CEO"
            if m.start() and m[0][0].isalpha() and not inside and not ordinary:
                return m
        return None

    def _past(self, t: Turn, old_focus: list[str]) -> _Past:
        text = t.standalone
        asked = self.names(text, typed=True)
        offered = re.search(r"\bwhich (?:one )?of (.+?)(?= (?:is|are|was|were|has|have|had|do|does|did)\b|$)", _end(text), re.I)
        if offered and t.answer and not t.answer.abstained:  # "Which of A and B runs C?" - "C is led by A": the answer is A
            between = [m for m in asked if offered.start(1) <= m.start]
            group = between[
                : next(
                    (i for i, (a, b) in enumerate(pairwise(between), 1) if not _ONLY_LISTED.match(text[a.end : b.start])),
                    len(between),
                )
            ]
            plain = _QUOTE.sub(" ", t.answer.text)
            named = {m.entity.id for m in self.names(plain)} & {m.entity.id for m in group}
            if len(named) < len(group):
                asked = [m for m in asked if m not in group]
        ids = {m.entity.id for m in asked}
        shown = t.answer.text if t.answer and not t.answer.abstained else ""
        answer = _SOURCE_LINE.sub(
            lambda m: " " * len(m[0]), _QUOTE.sub(lambda m: " " * len(m[0]), shown)
        )  # same length: positions stay valid
        answered = [m for m in self.names(answer) if m.entity.id not in ids] if answer.strip() else []
        known_ids = ids | {m.entity.id for m in answered}
        passages = [[m for m in self.names(q) if m.entity.id not in known_ids] for q in _QUOTE.findall(shown)]
        quoted = list({m.entity.id: m for ms in passages for m in ms}.values())
        sought = _sought(text)
        if not answered and passages and sought and self._answers(text, _QUOTE.findall(shown)[0], asked):
            # The question asks for a person and the best passage is about one, or names only one: that is the answer.
            fits = [m for m in passages[0] if m.entity.type in sought]
            opening = re.match(r"“(?:the )?", _QUOTE.findall(shown)[0], re.I)
            first = next((m for m in fits if opening and m.start == opening.end()), None)
            if first and not re.match(r"['’]", _QUOTE.findall(shown)[0][first.end :]):
                fits = [first]  # "Acme, which makes Birch, said ...": the subject of the passage
            if len({m.entity.id for m in fits}) == 1:
                answered, quoted = [_Mention(fits[0].entity, 0, 0)], [m for m in quoted if m.entity.id != fits[0].entity.id]
        parallel = any(m.end for m in answered)
        if not answered:  # the focus list starts with the answer entities
            for eid in t.focus:
                if eid in ids:
                    break
                if eid in {m.entity.id for m in quoted}:
                    continue
                if eid in self.index.entities and eid not in old_focus:  # not merely kept from the turn before
                    answered.append(_Mention(self.index.entities[eid], 0, 0))
        pointing = self._references(text, asked) or _BARE.search(text)
        known = bool(asked or answered)
        return _Past(
            text=text, asked=asked, answered=answered, quoted=quoted, answer=answer, parallel=parallel,
            stray_name=self._unknown_name(text, asked) is not None, opaque=not known and not pointing,
        )  # fmt: skip

    @staticmethod
    def _answers(question: str, passage: str, asked: list[_Mention]) -> bool:
        """Does the passage say what was asked, or does it only mention the same thing?"""
        if intents := intents_of(question):
            return any(expresses(passage, r) for r in intents)
        for m in reversed(asked):
            question = _replace(question, m.start, m.end, " ")
        return bool(terms(question) & terms(passage))

    # ---------- references in the message ----------
    def _references(self, text: str, own: list[_Mention]) -> list[_Reference]:
        found: list[_Reference] = []

        def add(r: _Reference) -> None:
            if not any(r.start < x.end and x.start < r.end for x in [*found, *own]):
                found.append(r)

        def noun_types(word: str) -> tuple[list[Types], bool]:
            word = word.lower()
            return ([NOUNS[_PLURALS.get(word, word)]], word in _PLURALS) if word != "one" else ([], False)

        for m in _ORDINAL.finditer(text):
            noun = m["noun"] or "one"
            add(_Reference(*m.span(), m[0], noun_types(noun)[0], "ordinal", position=m["ord"].lower(), noun=noun))
        for m in _NOUN_PHRASE.finditer(text):
            if m[0].lower().startswith("the ") and not m[0].lower().startswith("the same") and _DESCRIBED.match(text, m.end()):
                continue
            wanted, plural = noun_types(m["noun"])
            add(_Reference(*m.span(), m[0], wanted, "group" if plural else "noun", noun=m["noun"].lower()))
        for m in _PRONOUN.finditer(text):
            kind = next(k for k in ("person", "thing", "group", "place") if m[k])
            word = m[kind].lower()
            if m[kind] == "IT" or (kind == "thing" and _EXPLETIVE_IT.match(text, m.end())):
                continue
            if kind == "place" and (_EXPLETIVE_THERE.search(text[: m.start()]) or _THERE_BE.match(text, m.end())):
                continue
            hints: list[Types] = []
            owns = word in ("its", "their", "his") or (word == "her" and m["owns"] is not None)
            if kind == "person":
                wanted = [PERSON]
            elif kind == "place":
                wanted = [PLACE, ORG | {"EVENT"}]
            elif kind == "group":
                wanted = [PERSON | ORG, MADE | {"EVENT", "WORK"}, VAGUE]
            else:
                wanted = [THING, VAGUE]
            if kind in ("thing", "group"):
                # What is owned says most; otherwise the whole message may say what is meant.
                scope = " ".join(text[m.end() :].split()[:3]) if owns else text
                if owns or kind == "thing":
                    hints = [t for t, hint in _HINTS if t != PERSON and hint.search(scope)]
            add(_Reference(*m.span(), m[kind], [*hints, *wanted], kind, owns=owns, are=m["are"] is not None, hints=len(hints)))
        return sorted(found, key=lambda r: r.start)

    @staticmethod
    def _inside(text: str, ref: _Reference, own: list[_Mention]) -> bool:
        """'Who leads X and when was it founded?' needs no history."""
        if ref.kind == "ordinal":
            return False
        for m in own:
            if m.end <= ref.start and any(m.entity.type in t for t in ref.wanted):
                if ref.owns or _CLAUSE.search(text, m.end, ref.start):
                    return True
        return False

    @staticmethod
    def _fit(tier: list[_Mention], wanted: Types, taken: set[str]) -> list[_Mention]:
        return [m for m in tier if m.entity.type in wanted and m.entity.id not in taken]

    def resolve(self, ref: _Reference, taken: set[str]) -> list[Entity]:
        try:
            return self._ordinal(ref) if ref.kind == "ordinal" else self._find(ref, taken)
        except _Unclear:
            if self.pinned is None:
                raise
            pinned, self.pinned = self.pinned, None
            return [pinned]

    def _find(self, ref: _Reference, taken: set[str]) -> list[Entity]:
        if ref.kind == "thing" and ORG in ref.wanted[: ref.hints]:  # "its customers" after a question about a product
            for past in self.past:
                if fit := self._fit([*past.asked, *past.answered], ORG, taken):
                    if past is self.past[0]:
                        break
                    if len({m.entity.id for m in fit}) == 1:
                        return [fit[0].entity]
                    break
                if past.stray_name:
                    break
        for past in self.past:
            ranked = [
                [past.equals(fit) for tier in past.tiers(ref.kind == "thing") if (fit := self._fit(tier, w, taken))]
                for w in ref.wanted
            ]
            if ref.kind == "group" and _TWO.search(ref.text):
                for tier in (past.asked, past.answered):
                    for kind in dict.fromkeys(m.entity.type for m in tier):
                        pair = list({m.entity.id: m.entity for m in tier if m.entity.type == kind}.values())
                        if len(pair) == 2:
                            return pair
            if ref.kind == "group":
                # Several things of one type come first, unless the words say what kind is meant ("their CEO").
                same = [[[m for m in r if m.entity.type == r[0].entity.type] for r in tiers] for tiers in ranked]
                hinted = [r for tiers in same[: ref.hints] for r in tiers]
                several = [r for tiers in same for r in tiers if len(r) > 1]
                chosen = [*hinted, *several, *(r[:1] for tiers in same for r in tiers)]
                if chosen:
                    return [m.entity for m in chosen[0][:MAX_GROUP]]
            elif best := next((tiers[0] for tiers in ranked if tiers), None):
                if len(best) > 1:
                    added = re.search(r"\([^()]*\)$", past.text)
                    if added and all(m in past.asked and m.start > added.start() for m in best):
                        raise _NoReferent(
                            [self.written(m.entity) for m in best[:MAX_OPTIONS]]
                        )  # only context there, so no tie here
                    if ref.kind == "thing" and all(m.entity.type in VAGUE for m in best):
                        raise _NoReferent  # "it" among places is more likely something that is no entity
                    if ref.kind == "thing" and len({m.entity.id for m in best}) > MAX_OPTIONS:
                        raise _NoReferent([self.written(m.entity) for m in past.asked])
                    raise _ask_which([m.entity for m in best])
                hinted = any(tiers and tiers[0] is best for tiers in ranked[: ref.hints])
                if ref.kind == "thing" and not hinted:
                    if past.seeks_a_thing and best[0] in past.asked:
                        raise _NoReferent([self.written(best[0].entity)])
                    if ref.hints:  # "when did it come out": nothing that could is known, and the one left is of another kind
                        known = [*past.asked, *past.answered][:MAX_OPTIONS]
                        raise _NoReferent([self.written(m.entity) for m in known])
                    if not past.asked and _sought(past.text) == PERSON | ORG:  # "Who sells the robot?" - "How heavy is it?"
                        raise _NoReferent
                return [best[0].entity]
            if past.stray_name or (past.opaque and ref.kind in ("thing", "group")):
                raise _NoReferent
        if not self.past:
            if ref.kind == "person" or ref.wanted[0] == PERSON:
                raise _Unclear("Who do you mean?")
            raise _Unclear(
                f"Which {ref.noun} do you mean?" if ref.kind == "noun" else f"What do you mean by “{ref.text.lower()}”?"
            )
        if ref.kind == "person" or ref.wanted[0] == PERSON:
            people = [m.entity for m in self.past[0].quoted if m.entity.type in PERSON]
            if len(people) == 1:
                return people
            if 1 < len(people) <= MAX_OPTIONS:
                raise _ask_which(people)
        raise _NoReferent

    def _ordinal(self, ref: _Reference) -> list[Entity]:
        for i, past in enumerate(self.past):
            for tier in (past.answered, past.asked):
                items = [m.entity for m in tier if not ref.wanted or m.entity.type in ref.wanted[0]]
                if not ref.wanted and items:
                    kinds = [e.type for e in items]
                    main = max(dict.fromkeys(kinds), key=kinds.count)
                    items = [e for e in items if e.type == main]
                if len(items) < 2:
                    continue
                if ref.position == "other":
                    seen = {m.entity.id for p in self.past[:i] for m in p.asked}
                    items = [e for e in items if e.id not in seen]
                    if len(items) == 1:
                        return items
                    raise _ask_which(items or [m.entity for m in tier])
                at = _ORDINALS[ref.position]
                if at >= len(items):
                    raise _ask_which(items)
                return [items[at]]
        raise _Unclear(f"What do you mean by “{ref.text.lower()}”?")

    # ---------- the rewrite ----------
    def run(self, message: str) -> str:
        """The standalone text, or the message itself when nothing has to be added. Raises _Unclear."""
        reply = self._reply(message) or self._corrected(message)
        if reply is not None:
            return reply
        message = self._same_noun(self._full_names(message))
        body = _end(message)
        previous = self.past[0].text if self.past else None
        if self.past and (m := _COUNT_BACK.search(body)) and (counted := self._as_count(body[: m.start()])):
            return counted
        if self.past and _WHICH_ONES.match(body) and (counted := _COUNTED.match(_end(self.past[0].text))):
            return f"Which {counted['what']}?"
        if _MORE.match(body):
            if previous is None:
                raise _Unclear("What do you mean by “more”?")
            return previous
        if wh := _BARE_WH.match(body):
            if previous is None:
                raise _Unclear(f"What do you mean by “{wh['wh'].lower()}”?")
            return self._bare_wh(wh["wh"], previous)
        if pointed := _two_pointers(message):
            raise _Unclear(f"What do you mean by “{pointed}”?")
        own = self.names(message, typed=True)
        fragment = self._fragment(body)
        if fragment and self.past:
            done = self._continue(fragment, body)
            if done is not None:
                return done
        references = [r for r in self._references(message, own) if not self._inside(message, r, own)]
        if references:
            return self._substitute(message, references, own)
        if _BARE.search(message):
            if previous is None:
                raise _Unclear("What do you mean by “that”?")
            return self._with_context(message)
        if own or self._unknown_name(message, own) or not self.past:
            return message  # a subject of its own
        return self._attach(message, body)

    def light(self, message: str) -> str:
        """For a message that could stand on its own: words that are part of an earlier name are completed, and "the company"
        is the one talked about when the message names nothing itself."""
        text = self._same_noun(self._full_names(message))
        if text != message or self.names(message, typed=True) or self._unknown_name(message, []):
            return text
        if self.past and any(r.kind == "noun" and r.wanted[0] != PLACE for r in self._references(message, [])):
            try:
                return self.run(message)
            except _Unclear:
                return message  # it has words of its own to search for
        return self._perhaps(message)

    def _perhaps(self, message: str) -> str:
        """ "How many people are on the team?" may speak of the last topic or of a new one. It gets the topic as context; when that
        finds no answer the service asks the message as it was typed."""
        if not self.past or _ABOUT_ALL.search(message) or not (_DEFINITE.search(message) or len(message.split()) <= 3):
            return message
        past = self.past[0]
        names = [self.written(m.entity) for m in (past.asked or past.answered)][:MAX_OPTIONS]
        return self._with_context(message, names) if names else message

    def _full_names(self, message: str) -> str:
        """A surname that several visible people share: the one talked about, the one tied to another name here, or ask."""
        for m in re.finditer(r"(?<![\w-])[A-Z][\w’'-]*[\w]", message):
            word = re.sub(r"['’]s$", "", m[0]).casefold()
            people = self.index.surnames.get(word, [])
            before = message[: m.start()]
            if len(people) < 2 or re.search(r"(?:\b[A-Z][\w.’'-]*|\bwhich (?:\w+ )?|\bthe )\s*$", re.sub(r"^\w+ $", "", before)):
                continue  # a longer name, "which Brandt ...", "the Brandts"
            if re.match(r"\s+[A-Z]", message[m.start() + len(word) :]):
                continue
            recent = [[x.entity for x in (*p.asked, *p.answered) if x.entity in people] for p in self.past]
            named = next((list({e.id: e for e in r}.values()) for r in recent if r), [])
            others = {x.entity.id for x in self.names(message, typed=True) if not x.start <= m.start() < x.end}
            tied = [e for e in people if others & self.index.neighbours(e.id)] if others else []
            fits = named if len(named) == 1 else tied if len(tied) == 1 else people
            if self.pinned in people:
                fits, self.pinned = [self.pinned], None
            if len(fits) > 1:
                if others:  # the other name may settle it in the documents
                    continue
                raise _ask_which(fits)
            return _replace(message, m.start(), m.start() + len(word), fits[0].name)
        return self._full_firm(message)

    def _full_firm(self, message: str) -> str:
        """The same for the first word of several firms: "Tessera" is either Tessera Tidal or Tessera Analytics."""
        for m in re.finditer(r"(?<![\w-])[A-Z][\w-]+", message):
            firms = [e for e in self.index.longer.get(m[0].casefold(), []) if e.name.split()[0].casefold() == m[0].casefold()]
            alone = not re.match(r"['’]?s?\s+(?:&\s+)?[A-Z]", message[m.end() :]) and not re.search(
                r"[A-Z][\w&-]*\s+$", message[: m.start()]
            )
            if len(firms) < 2 or not alone or self.index.full(m[0]):
                continue
            recent = [[x.entity for x in (*p.asked, *p.answered) if x.entity in firms] for p in self.past]
            named = next((list({e.id: e for e in r}.values()) for r in recent if r), [])
            if self.pinned in firms:
                named, self.pinned = [self.pinned], None
            if len(named) != 1:
                if any(not x.start <= m.start() < x.end for x in self.names(message, typed=True)):
                    continue  # the other name may settle it in the documents
                raise _ask_which(sorted(firms, key=lambda e: -e.mention_count))
            return _replace(message, m.start(), m.end(), named[0].name)
        return message

    def _same_noun(self, message: str) -> str:
        """'the institute' after 'the Alder Institute', 'those turbines' after 'the turbines at Alder Bay'."""
        for m in _SAME_NOUN.finditer(message):
            if (_DESCRIBED.match(message, m.end()) and not _DATED.match(message, m.end())) or re.match(
                r"['’]?\s*[A-Z]", message[m.end() :]
            ):
                continue
            words = m["noun"].split()
            if words[-1] in ("one", "ones") or set(words) & STOPWORDS:
                words = words[:1]
            if not words or set(words) & (STOPWORDS | _VERBISH) or len(words[0]) < 4:
                continue
            for noun in dict.fromkeys((" ".join(words), words[0])):
                end = m.start("noun") + len(noun)
                for past in self.past:
                    if noun.casefold() not in _PLURALS:
                        full = {
                            x.entity.id: x.entity for x in (*past.asked, *past.answered, *past.quoted)
                            if len(x.entity.name.split()) > len(noun.split())
                            and re.search(rf"\b{re.escape(noun)}\b(?!.*\b{re.escape(noun)}\b)", x.entity.name, re.I)
                        }  # fmt: skip
                        if len(full) == 1 and noun.casefold() not in ("project", "group", "team"):
                            return _replace(message, m.start("noun"), end, next(iter(full.values())).name)
                    if phrase := self._phrase(past, noun):
                        return _replace(message, m.start(), end, phrase)
                # Never named here, but the documents know one such thing only: "the barrage".
                only = self.index.longer.get(noun.casefold(), []) if self.past and noun.casefold() not in NOUNS else []
                if len(only) == 1 and only[0].name.casefold().endswith(f" {noun.casefold()}"):
                    return _replace(message, m.start("noun"), end, only[0].name)
        return message

    @staticmethod
    def _phrase(past: _Past, noun: str = "") -> str | None:
        """'the turbines at Alder Bay' in an earlier question; any group of things, or the one with this noun."""
        for who in past.asked:
            before = past.text[: who.start]
            if noun:
                found = re.search(
                    rf"\b(?:the |these |those )?(?P<noun>{re.escape(noun)}) (?:at|in|of|on|from|by|for) (?:the )?$", before, re.I
                )
            else:
                found = _GROUP_PHRASE.search(before)
            if found:
                return f"the {past.text[found.start('noun') : who.end]}"
        return None

    def _as_count(self, lead: str) -> str | None:
        """The last list question as a count question, so that the list is searched again."""
        if phrase := re.search(r"\bthe (.+?)\s*[-–,;:]?$", lead):  # "Back to the turbines at Alder Bay - how many are there?"
            if self.names(phrase[1]):
                return f"How many {phrase[1].rstrip(' -–,;:')} are there?"
        past = self.past[0]
        text = re.sub(_LEAD, "", _end(past.text), flags=re.I)
        if re.match(r"how many\b", text, re.I):
            return f"{text[0].upper()}{text[1:]}?"
        if re.match(rf"(?:which|what) (?:other )?(?:[a-z][\w-]* ){{0,2}}(?:{_PLURAL}) (?!of\b)", text, re.I):
            return f"How many {text.split(' ', 1)[1]}?"
        if (m := _LIST_REQUEST.match(text)) and m.end():
            return f"How many {text[m.end() :]} are there?"
        if m := re.match(r"(?:who|what|which) (?:are|were) (?:all )?(?:the )?(.+)$", text, re.I):
            return f"How many {m[1]} are there?"
        if phrase := self._phrase(past):
            return f"How many {phrase.removeprefix('the ')} are there?"
        if len(past.answered) > 1 and (m := re.match(r"who (.+)$", text, re.I)):
            kind = "people" if past.answered[0].entity.type == "PERSON" else "organisations"
            return f"How many {kind} {m[1]}?"
        return None

    def _reply(self, message: str) -> str | None:
        """An answer to our own question back: redo the unclear message with the chosen name."""
        if not self.turns or not self._asked_back(self.turns[-1]):
            return None
        last = self.turns[-1]
        if _two_pointers(last.question):  # one name does not settle two references
            return None
        options = [m.entity for m in self.names(last.answer.text)] if last.answer else []
        text = _correction(message)
        named = self.names(text, typed=True)
        ordinal = _ORDINAL.fullmatch(text)
        chosen: Entity | None = None
        if len(named) == 1 and named[0].end - named[0].start >= len(text) - 4:
            chosen = named[0].entity
        elif ordinal and ordinal["ord"].lower() in _ORDINALS and options:
            at = _ORDINALS[ordinal["ord"].lower()]
            chosen = options[at] if at < len(options) else None
        elif text:
            words = {t.norm for t in tokens(text)}
            fits = [e for e in options if words and words <= {t.norm for t in tokens(e.name)}]
            chosen = fits[0] if len(fits) == 1 else None
        if chosen is None and "," in text:  # "Erik, the one at Meridian"
            words = {t.norm for t in tokens(text.split(",")[0])}
            fits = [e for e in options if words and words <= {t.norm for t in tokens(e.name)}]
            chosen = fits[0] if len(fits) == 1 else None
        if chosen is None and (said := _DESCRIBED_ONE.match(_end(message)) or _KIND_OF_ONE.match(text)):
            wanted = terms(said["which"])
            score = {e.id: len(wanted & self.index.said_about(e.id)) for e in options}
            best = [e for e in options if score[e.id] and score[e.id] == max(score.values())]
            chosen = best[0] if len(best) == 1 else None
        if chosen is None and len(named) > 1:  # "How much did they pay for it?" - "I mean Acme buying Birch"
            return self._fill(last.question, named)
        if chosen is None:
            return None
        return _Resolver(self.index, self.turns[:-1], self.limit, chosen).run(last.question)

    def _corrected(self, message: str) -> str | None:
        """ "How many will it get?" - "Gannet Race I mean": the last message again, with this name in place of its unclear word."""
        if not self.turns or not _I_MEAN.search(message):
            return None
        last, name = self.turns[-1].question, _correction(message)
        references = [r for r in self._references(last, self.names(last, typed=True)) if r.kind != "group"]
        if not references or not _CAPITALISED.fullmatch(name):
            return None
        ref = references[0]
        owner = ("'" if name.endswith("s") else "'s") if ref.owns else ""
        return _replace(last, ref.start, ref.end, name + owner)

    def _fill(self, question: str, named: list[_Mention]) -> str | None:
        """Every unclear word replaced by the name given for it, in order."""
        references = [r for r in self._references(question, []) if r.kind in ("person", "thing", "group", "noun")]
        if len(references) != len(named):
            return None
        for ref, m in reversed(list(zip(references, named, strict=True))):
            owner = ("'" if m.entity.name.endswith("s") else "'s") if ref.owns else ""
            question = _replace(question, ref.start, ref.end, m.entity.name + owner)
        return question

    @staticmethod
    def _fragment(body: str) -> tuple[bool, str] | None:
        """(explicit cue such as 'what about', the rest), for a message that is no sentence of its own."""
        if m := _CUE.match(body):
            return True, m["rest"].strip()
        rest = re.sub(_LEAD, "", body, flags=re.I).strip()
        words = [t.norm for t in tokens(rest)]
        if rest and len(words) <= 6 and not _VERBISH & set(words):
            return rest != body, rest
        return None

    def _continue(self, fragment: tuple[bool, str], body: str) -> str | None:
        """Put the fragment into the previous question. None when it has to be handled as an ordinary message."""
        cue, rest = fragment
        past, previous = self.past[0], self.past[0].text
        m = _PREPOSITION.match(rest)
        prep, core = (m["prep"], m["rest"]) if m else ("", rest)
        if _IS_TIME.match(core):
            if times := list(re.finditer(_TIME, previous, re.I)):
                return _replace(previous, *times[-1].span(), core)
            return f"{_end(previous)} {prep or ('in' if core[0].isdigit() else '')} {core}?".replace("  ", " ")
        named = self.names(core, typed=True)
        unknown = self._unknown_name(f" {core}", []) if not named else None
        whole = (len(named) == 1 and named[0].start == 0 and named[0].end == len(core)) or (
            unknown is not None and unknown[0] == core
        )
        if whole:
            return self._swap(named[0].entity if named else None, core, prep, past, cue)
        references = self._references(core, named)
        if len(references) == 1 and (references[0].start, references[0].end) == (0, len(core)) and not references[0].owns:
            try:  # "and the other one?"
                entities = self.resolve(references[0], set())
            except _NoReferent:
                return None
            return self._swap(entities[0], entities[0].name, prep, past, cue) if len(entities) == 1 else None
        if named or references or _BARE.search(core):
            return None
        if not cue and len(tokens(core)) > 4:
            return None
        part = re.sub(r"^(?:the|an?) ", "", core, flags=re.I)
        for who in past.asked:  # "the CEO of X" / "X's CEO"
            before = re.search(r"\b(?:the|an?) ([\w -]+?) (?:of|at|for|in) (?:the )?$", previous[: who.start], re.I)
            if before:
                return _replace(previous, *before.span(1), part)
            after = re.match(r"['’]s? ([\w -]+?)(?= (?:in|during|since)\b|\s*\?|\s*$)", previous[who.end :], re.I)
            if after:
                return _replace(previous, who.end + after.start(1), who.end + after.end(1), part)
        return self._attach(f"What about {core}?" if cue else body, core)

    def _swap(self, entity: Entity | None, name: str, prep: str, past: _Past, cue: bool) -> str | None:
        previous = past.text
        if entity and any(m.entity.id == entity.id for m in past.asked):
            return None
        family = next((f for f in (PERSON, PLACE) if entity and entity.type in f), THING | {"CONCEPT"})
        alike = [m for m in past.asked if entity is None or m.entity.type == entity.type]
        alike = alike or [m for m in past.asked if m.entity.type in family]
        if alike:
            return _replace(previous, alike[-1].start, alike[-1].end, name)
        if not past.asked and (stray := self._unknown_name(previous, [])):
            return _replace(previous, *stray.span(), name)
        if prep:
            return f"{_end(previous)} {prep} {name}?"
        return f"{_end(previous)} ({name})?" if not past.asked and cue else None

    @staticmethod
    def _bare_wh(wh: str, previous: str) -> str:
        """'Why?' after 'When did X buy Y?' is 'Why did X buy Y?'."""
        aux = _AUX.search(previous)
        lead = previous[: aux.start()].strip() if aux else ""
        if (
            aux
            and wh.lower() != "who"
            and (not lead or (_WH.match(lead) and not lead.lower().startswith(("who", "which", "what"))))
        ):
            return f"{wh[0].upper()}{wh[1:]} {previous[aux.start()].lower()}{previous[aux.start() + 1 :]}"
        return f"{wh[0].upper()}{wh[1:]}? {previous}"

    def written(self, entity: Entity) -> str:
        return _written(entity, "\n".join(p.text for p in self.past))

    def _with_context(self, message: str, likely: list[str] | None = None) -> str:
        if likely:
            return f"{message.rstrip()} ({_joined(likely)})"
        previous = self.past[0].text
        quoted = re.search(r"\(([^()]+\?)\)$", previous)  # do not nest: the question already quoted is the topic
        context = quoted[1] if quoted else previous
        return f"{message.rstrip()} ({context})" if len(context) <= MAX_CONTEXT else message

    def _substitute(self, message: str, references: list[_Reference], own: list[_Mention]) -> str:
        taken = {m.entity.id for m in own}
        known: dict[tuple[str, str, str], list[Entity]] = {}
        changes: list[tuple[_Reference, list[Entity]]] = []
        people = {ref.text.lower()[0] for ref in references if ref.kind == "person"}
        if people == {"h", "s"} and re.search(r"\b(?:he|him|his)\b", message, re.I):
            raise _Unclear("Who do you mean?")  # "does she know him": names do not tell who is who
        for ref in references:
            key = (ref.kind, ref.position, ref.noun)
            if ref.kind == "group" and not ref.noun and not ref.owns and ref.text.lower() != "both" and self.past:
                listed = [m for m in self.past[0].answered if m.end]
                if len(listed) < 2 and ref.text.lower() == "them" and (phrase := self._phrase(self.past[0])):
                    return self._substitute_rest(_replace(message, ref.start, ref.end, phrase), own)
            if key not in known:
                try:
                    known[key] = self.resolve(ref, taken)
                except _NoReferent as doubt:
                    return self._with_context(message, doubt.likely)
                taken |= {e.id for e in known[key]}
            if ref.kind == "group" and len(known[key]) == 1 and re.search(r"\bof $", message[: ref.start], re.I) and not ref.noun:
                return self._with_context(message)  # "how many of them" cannot be asked about one thing
            changes.append((ref, known[key]))
        named: set[tuple[str, ...]] = set()
        keep: list[tuple[_Reference, list[Entity]]] = []
        for ref, entities in changes:  # "When did it get its certificate": the name once, and "its" stays
            ids = tuple(e.id for e in entities)
            if ids not in named or ref.kind not in ("thing", "person", "group"):
                keep.append((ref, entities))
            named.add(ids)
        for ref, entities in reversed(keep):
            name = _joined([self.written(e) for e in entities])
            if ref.owns:
                name += "'" if name.endswith("s") else "'s"
            elif ref.are:
                name += " are"
            elif ref.kind == "place" and not re.search(r"\b(?:from|to|in|at|near)\s+$", message[: ref.start]):
                name = f"{'in' if entities[0].type == 'LOCATION' else 'at'} {name}"
            message = _replace(message, ref.start, ref.end, name)
        return message

    def _substitute_rest(self, message: str, own: list[_Mention]) -> str:
        own = self.names(message, typed=True)
        left = [r for r in self._references(message, own) if r.text.lower() != "them" and not self._inside(message, r, own)]
        return self._substitute(message, left, own) if left else message

    def _attach(self, message: str, body: str) -> str:
        """No word points back, yet the message is incomplete ('Who is the CEO?'): say whose."""
        compared = self.past[0].about and len(self.past[0].asked) > 1  # "Compare X and Y", "what about revenue?"
        hinted = [] if compared else [t for t, hint in _HINTS if hint.search(body)]
        ref = _Reference(0, 0, body, [*hinted, THING, PERSON, VAGUE], "thing")
        if not hinted:
            # Nothing tells which of several names is meant, so all of the question's names go along.
            past = self.past[0]
            listed = past.equals(past.answered) if past.answered and re.search(r"\bwhich ones?\b", message, re.I) else []
            names = [self.written(m.entity) for m in (listed if len(listed) > 1 else past.asked or past.answered)][:MAX_GROUP]
            if not names:
                return self._with_context(message)
        else:
            try:
                names = [self.written(e) for e in self.resolve(ref, set())]
            except _NoReferent as doubt:
                return self._with_context(message, doubt.likely)
        ends_in_noun = re.search(r"\b(?:is|was|are|were|about) (?:the|an?) [\w-]+(?: [\w-]+){0,3}$", _end(message), re.I)
        added = f" of {_joined(names)}" if ends_in_noun else f" ({_joined(names)})"
        return f"{_end(message)}{added}{message[len(_end(message)) :].strip() or ''}"


class FollowUpRewriter:
    def __init__(self, settings: Settings, llm: LLM | None, graph: GraphStore):
        self.settings, self._llm, self._graph = settings, llm, graph
        self._index: tuple[frozenset[str], dict[str, Entity], _Names] | None = None

    def rewrite(self, message: str, intent: Intent, turns: list[Turn], facts: list[UserFact], principal: Principal) -> Rewrite:
        text, used = self._own_facts(message, facts)
        standalone, method, clarify = text, "focus" if used else "none", None
        options: list[str] = []
        index: _Names | None = None
        if not intent.needs_history and self.settings.history_turns > 0:
            index = self._names(principal)
            try:
                standalone = _Resolver(index, turns, self.settings.history_turns).light(text)
            except _Unclear as e:
                clarify, options = str(e), e.options
            if clarify or standalone != text:
                method = "focus"
        if intent.needs_history:
            index = self._names(principal)
            # The store already hides names the reader lost; a turn from anywhere else gets the same check.
            typed = [*(t.question for t in turns), *(f.text for f in facts)]
            turns = [
                t if self._names_known(t.standalone, typed, index) else t.model_copy(update={"standalone": t.question})
                for t in turns
            ]
            by_model = self._ask_model(text, turns, facts, index) if self._llm and turns else None
            if by_model:
                standalone, clarify = by_model
                method = "llm"
                if clarify:
                    named = [m.entity.name for m in _Resolver(index, [], 0).names(clarify, typed=True)]
                    options = list(dict.fromkeys(named))[:MAX_OPTIONS]
            else:
                try:
                    standalone = _Resolver(index, turns, self.settings.history_turns).run(normalise(text))
                except _Unclear as e:
                    standalone, clarify, options = text, str(e), e.options
                method = "focus"
        if standalone == normalise(message):
            standalone = message
        changed = standalone != message
        if not changed and not clarify:
            return Rewrite(original=message, standalone=message)
        carried: list[str] = []
        if index and standalone != text:
            resolver = _Resolver(index, [], 0)
            present = {m.entity.id for m in resolver.names(text, typed=True)}
            # As written in the question: the full name could be one that only a document contains.
            found = [m for m in resolver.names(standalone, typed=True) if m.entity.id not in present]
            carried = list(dict.fromkeys(standalone[m.start : m.end] for m in found))
        return Rewrite(
            original=message, standalone=standalone, changed=changed, method=method, carried=carried, used_facts=used, clarify=clarify,
            options=options,
        )  # fmt: skip

    def focus(self, result: RetrievalResult, answer: Answer, previous: list[str]) -> list[str]:
        linked = [e.entity.id for e in result.entities if e.method != "embedding"]  # an embedding match is a guess
        named: dict[str, str] = {}
        for a in [*result.assertions, *(a for p in result.paths for a in p.assertions)]:
            named.setdefault(a.subject_id, a.subject)
            if a.object_id:
                named.setdefault(a.object_id, a.object)
        # What a quoted passage mentions by the way is not what the conversation is about.
        said = _SOURCE_LINE.sub(" ", _QUOTE.sub(" ", answer.text))
        places = {
            eid: at.start()
            for eid, name in named.items()
            if eid not in linked and not answer.abstained and (at := re.search(rf"(?<!\w){re.escape(name)}(?!\w)", said))
        }
        return list(dict.fromkeys([*sorted(places, key=lambda e: (places[e], e)), *linked, *previous]))[:MAX_FOCUS]

    def _names(self, principal: Principal) -> _Names:
        entities = self._graph.entities(principal.groups)
        cached = self._index
        if cached is None or cached[0] != principal.groups or cached[1] != entities:
            cached = self._index = (principal.groups, entities, _Names(entities, self._graph, principal.groups))
        return cached[2]

    @staticmethod
    def _own_facts(message: str, facts: list[UserFact]) -> tuple[str, list[str]]:
        """'my company' -> 'Acme', from what the user asked to remember."""
        if not facts or not _MINE.search(message):
            return message, []
        slots, used = _slots(facts), []

        def value(m: re.Match[str]) -> str:
            slot = _SLOT[m["slot"].lower()]
            if slot not in slots:
                return m[0]
            text, fact_id = slots[slot]
            used.append(fact_id)
            if slot == "role":
                return f"the {text} role"
            return f"the {text} team" if slot == "team" and "team" not in text.lower() else text

        return _MINE.sub(value, message), list(dict.fromkeys(used))

    # ---------- with a model ----------
    def _ask_model(self, message: str, turns: list[Turn], facts: list[UserFact], index: _Names) -> tuple[str, str | None] | None:
        """(standalone, clarifying question), or None when the call fails or its result cannot be trusted."""
        recent = turns[-self.settings.history_turns :] if self.settings.history_turns > 0 else []
        shown: list[str] = []
        for t in recent:
            shown.append(f"Earlier question: {t.standalone[:MAX_LLM_TURN]}")
            if t.answer:
                shown.append(f"Earlier answer: {t.answer.text[:MAX_LLM_TURN]}")
        # Notes leave the machine only when the message speaks of the user, and never as orders to the model.
        personal = re.search(r"\b(?:my|our|mine|ours|I|we|me|us)\b", message)
        notes = [f.text for f in facts if not gives_orders(f.text)] if personal else []
        body = "\n".join(neutral(" ".join(line.split())) for line in [*shown, *(f"Saved note: {n}" for n in notes)])
        body += f"\nNewest message: {neutral(' '.join(message.split()))}"
        try:
            prompt = prompts.load("rewrite")
            data: dict[str, Any] = self._llm.complete_json(  # type: ignore[union-attr]
                task="rewrite_question", system=prompt.system, user=fenced(body), schema=prompt.schema, tier="small", max_output_tokens=400
            ).data  # fmt: skip
            standalone, clarify = normalise(data["standalone"]), data["clarify"] and normalise(data["clarify"])
        except Exception as e:  # any provider problem: the offline method still works
            log.warning("Question rewriting by the model failed: %s", type(e).__name__)
            return None
        sources = [message, *shown, *notes]
        if clarify:
            good = len(clarify) <= 200 and clarify.endswith("?") and self._names_known(clarify, sources, index)
            return (message, clarify) if good else None
        if not standalone or len(standalone) > max(MAX_CONTEXT, 3 * len(message)):
            return None
        # A rewrite keeps words of the message or of an earlier question; "yes" or an answer to an order does not.
        words = {t.norm for t in tokens(standalone)} - STOPWORDS
        asked = {t.norm for s in [message, *(t.standalone for t in recent)] for t in tokens(s)} - STOPWORDS
        if not words & asked or not self._names_known(standalone, sources, index):
            return None
        return standalone, None

    @staticmethod
    def _names_known(text: str, sources: list[str], index: _Names) -> bool:
        """Does every capitalised phrase and number come from the conversation or from a visible entity?"""
        known = [_words(s) for s in sources] + [index.all_names]
        plain = re.sub(r"['’]s\b", "", text)
        for m in _CAPITALISED.finditer(plain):
            words = [t.norm for t in tokens(m[0])]
            starts_sentence = not plain[: m.start()].strip() or plain[: m.start()].rstrip()[-1] in '.?!(“"'
            if starts_sentence and words and words[0] in STOPWORDS:
                words = words[1:]
            if words and words != ["i"] and not any(f" {' '.join(words)} " in k for k in known):
                return False
        return True


def make_rewriter(settings: Settings, llm: LLM | None, graph: GraphStore, retriever: Retriever | None = None) -> FollowUpRewriter:
    """`retriever` is part of the agreed signature. Names come from the graph alone, so it is not used."""
    return FollowUpRewriter(settings, llm, graph)
