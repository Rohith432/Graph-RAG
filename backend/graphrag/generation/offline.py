"""Answers made of verbatim sentences and templated assertion statements. Deterministic, no model."""

from __future__ import annotations

import math
import re
from collections import Counter

import numpy as np

from ..config import Settings
from ..interfaces import GraphStore
from ..models import Answer, Community, Intent, Principal, RetrievalResult
from ..retrieval.text import content_terms
from ..understanding.phrasing import has_other_words, synonyms
from .asks import read_asks
from .chain import State, Walker, is_next, last_clause, wants_list
from .compare import compare
from .draft import Draft, weak_evidence
from .evidence import Source, Sources, known_assertions
from .judge import Judge
from .listing import list_answer
from .listquery import counts
from .statements import expresses, intents_of, statement
from .text import DAY, Question, fits_expected, foreign_names, name_form, read_question, sentences, squash, terms

MAX_SENTENCES = 2
MAX_LIST = 4
MAX_THEMES = 4
MAX_LEAD = 3  # sentences before a quote that may be needed to know who "it" is
MAX_QUOTE = 400
MAX_SIMILAR = 3
JUDGED_PASSAGES = 6
JUDGED_SENTENCES = 40
JUDGED_QUOTES = 2
JUDGED_WORDINGS = 3
JUDGED_AGAIN = 10
_NO_TOPIC = frozenset(
    "best right ideal good time way place month season day date year many much long often far kind type number amount happen happens need use used thing get".split()
)
NAMED_SHARE = 0.3
ON_TOPIC = 0.5  # share of the words for the thing asked about that a passage has to hold
_UNTIL = re.compile(r"\buntil (?:[A-Z]\w+ )?((?:1[5-9]|20)\d\d)\b")
JUDGE_MIN = 3.0  # below this the best sentence is too likely to be beside the question (experiments/question_tuning.json)
JUDGE_VETO = -0.3  # all 32 right quotes of the practice sets score above it, 5 of 21 wrong ones below
_HEARSAY = re.compile(
    r"\b(?:in talks|rumou?rs?|is said to|reportedly|about to (?:buy|sell|take)|the favourite|word is|people who (?:\w+ )?know)\b",
    re.I,
)
JUDGE_MARGIN = 2.0
_UNTOLD = re.compile(
    r"\b(?:not|never|un)[ -]?(?:been )?(?:disclosed|announced|published|known|stated|specified|revealed|decided)\b", re.I
)
JUDGE_ALONE, JUDGE_GAP = -3.6, 4.5  # or below it, when nothing else comes near
SAYS_SO = 1.5  # added when the sentence has a word of the question, or a like one, for what is done
# A sentence on the present state, or on one step of two, looks just like the answer to these.
_NOT_BY_LIKENESS = re.compile(
    r"\b(?:before|until|as of|previous(?:ly)?|former(?:ly)?|used to|follow(?:ed|s)|succe(?:eded|ssor)|replaced|took over|taken over)\b"
    r"|\bthe [\w-]+ of the [\w -]+? of\b",
    re.I,
)
# Share of the question's content words (rarity-weighted, names excluded) that the chosen evidence has to cover.
MIN_ATTRIBUTE_COVERAGE = 0.5
# A later sentence must be nearly as good as the best one to be worth reading.
KEEP_RATIO = 0.8
GRAPH_MODES = ("local", "multi_hop", "global")

_OVERVIEW = re.compile(
    r"\b(?:overview|overall|summar\w+|themes?|topics?|trends?|in general|big picture"
    r"|(?:main|key|major|central) (?:points?|ideas?|findings?|subjects?|issues?|takeaways?)|(?:documents?|corpus|collection|files?) about)\b",
    re.I,
)
# "She leads the sales team at Acme": a sentence that says whose team it means, and it is not the one asked about.
_PLACED = re.compile(r"\b(?:at|of|for)\s+(?:the\s+)?[A-Z]\w+")
# "... led by Ann Lee, with help from Bo Kim of Birch Ltd": whose man Bo Kim is does not say whose team it is.
_AFFILIATION = re.compile(r"(?<=[a-z] )((?:[A-Z][\w'’-]+ ){1,3})(?:of|at|from) (?:the )?(?:[A-Z][\w&-]*\s?)+")
_YES_NO = re.compile(r"\W*(?:is|are|was|were|does|do|did|has|have|had|can)\b", re.I)
_NEGATED = re.compile(r"\b(?:never|not|no longer|cannot|without|nor|\w+n['’]t)\b((?:[ -]\w+){1,4})", re.I)
_RENAMING = re.compile(r"\b(?:name|named|called|known as|renamed|trades?|trading)\b", re.I)
_OTHER_TIME = re.compile(
    r"\b(?:before|once|former(?:ly)?|now|today|currently|previous(?:ly)?|used to|original(?:ly)?|new|old)\b", re.I
)
# One function of a firm, whose holder is not its leader: "chief financial officer", "CFO", "finance director", "head of sales".
_CHIEF = re.compile(
    r"\b([Ff]inance|[Oo]perations|[Tt]echnology) chief\b|\b[Cc]hief (?!executive)(\w+)(?: officer)?\b|\b(C[FTOIMPS]O|c[ftoimps]o)\b"
    r"|\b(?!executive|managing|general|current|new|the|a|an)([a-z]+) (?:director|manager)\b"
    r"|\b(?:director|head) of (?!the\b|this\b|that\b|a\b|an\b)([a-z]+)\b"
)
_FINANCE, _OPERATIONS, _TECHNOLOGY = (
    "cfo|chief financial|chief finance|finance chief|finance director|head of finance",
    "coo|chief operating|chief operations|head of operations",
    "cto|chief technology|chief technical|head of technology|in charge of technology",
)
_OFFICERS = {
    "financial": _FINANCE, "finance": _FINANCE, "cfo": _FINANCE, "operating": _OPERATIONS, "operations": _OPERATIONS, "coo": _OPERATIONS,
    "technology": _TECHNOLOGY, "technical": _TECHNOLOGY, "cto": _TECHNOLOGY,
}  # fmt: skip
_CHANGE_OF_NAME = re.compile(r"\bchang\w+ (?:its|their|the)(?: \w+)? names?\b|\brenam\w+", re.I)
_RENAMED = re.compile(
    r"\b(?:formerly|previously|originally|once called|known (?:as|until|before)|renamed|used to be called|changed (?:its|their) name"
    r"|new name|old name|(?:dropped|changed|gave up|lost) (?:its|their|the) (?:\w+ )?name|(?:is|are|was) now (?:the|called|known))\b",
    re.I,
)


_STANDS_FOR = re.compile(
    r"\b(?-i:([A-Z][A-Za-z&]*[A-Z]))[\"”']?\s+(?:stands? for|mean|short for|an? (?:abbreviation|acronym))\b"
    r"|\b(?:abbreviation|acronym|initials|letters)\s+[\"“']?(?-i:([A-Z][A-Za-z&]*[A-Z]))\b",
    re.I,
)


class OfflineGenerator:
    name = "offline-extractive"

    def __init__(self, settings: Settings, graph: GraphStore, judge: Judge | None = None):
        self._settings, self._graph, self._judge = settings, graph, judge

    def answer(
        self, result: RetrievalResult, principal: Principal, intent: Intent | None = None, topic: frozenset[str] = frozenset()
    ) -> Answer:
        """`topic`: ids of the entities a follow-up such as "who founded it?" is about, when its own words do not name them."""
        draft = Draft(result, Sources(result), self.name)
        listed = bool(intent and intent.route == "list")
        if answer := list_answer(self._graph, principal, draft, asked=listed, may_abstain=listed):
            return answer
        answer = self._answer(result, principal, intent, draft, topic)
        if answer.abstained and not listed:  # "Who supports X?" has one answer or several; the lists may hold them
            draft = Draft(result, Sources(result), self.name)
            return list_answer(self._graph, principal, draft, asked=not counts(result.question), may_abstain=False) or answer
        return answer

    def _answer(
        self, result: RetrievalResult, principal: Principal, intent: Intent | None, draft: Draft, topic: frozenset[str]
    ) -> Answer:
        sources = draft.sources
        reason = weak_evidence(result, self._settings)
        question = read_question(result.question, result.entities)
        if reason:
            # Few words in common, as in "max hotel price": the model may still see what answers it.
            if not question.names and self._judged(draft, question, None, topic):
                return draft.finish(self._graph, principal, question)
            return draft.abstain(reason)
        missing = missing_name(question, result, sources)
        if missing:
            return draft.abstain(self._unknown(missing, principal))
        if intent and intent.comparison:
            text = compare(draft, Walker(self._graph, principal, result, sources, question), question)
            if text:
                return draft.finish(self._graph, principal, question, text)
        if short := _STANDS_FOR.search(question.text):
            return self._in_full(draft, short[1] or short[2], question, principal)
        broad = result.mode == "global" and bool(result.communities)
        if broad and _OVERVIEW.search(question.text):
            text = self._themes(draft, result.communities, principal, question, focused=False)
            if text:
                return draft.finish(self._graph, principal, question, text)
        if (late := _UNTIL.search(question.text)) and not any(late[1] in s for _, s in sources.trusted_sentences()):
            return draft.abstain("The documents found do not say who or what it was until then.")
        walker = None
        if result.mode in GRAPH_MODES or result.assertions or result.paths:
            walker = Walker(self._graph, principal, result, sources, question)
            text = self._verdict(draft, walker) if _YES_NO.match(question.text) else self._chains(draft, walker)
            if text:
                return draft.finish(self._graph, principal, question, text)
        problem = self._extract(draft, sources, question, walker, topic)
        if problem is None and self._beside_the_point(draft, question):
            draft.claims.clear()
            draft.citations.clear()
            problem = "The sentences found share words with the question but do not answer it."
        if problem is None or self._judged(draft, question, walker, topic):
            return draft.finish(self._graph, principal, question)
        if broad and not question.names and not question.links:
            text = self._themes(draft, result.communities, principal, question, focused=True)
            if text:
                return draft.finish(self._graph, principal, question, text)
        return draft.abstain(problem)

    def _in_full(self, draft: Draft, short: str, question: Question, principal: Principal) -> Answer:
        """ "What does ABC stand for?": a sentence that has both the short form and a name whose initials it is."""
        for chunk, s in draft.sources.trusted_sentences():
            if not re.search(rf"\b{re.escape(short)}\b", s):
                continue
            for m in re.finditer(r"[A-Z][\w-]*(?:\s+(?:(?:of|for|the|and|on|in|to|&)\s+)*[A-Z][\w-]*)+", s):
                words = re.findall(r"[\w]+", m[0])
                starts = ["".join(w[0] for w in words[i:]).upper() for i in range(len(words))]
                capitals = ["".join(w[0] for w in words[i:] if w[0].isupper()) for i in range(len(words))]
                if short.upper() in (*starts, *capitals) and draft.add(f"“{' '.join(s.split())}”", "explicit", [(chunk, s)]):
                    return draft.finish(self._graph, principal, question)
        return draft.abstain("The documents found do not say what it stands for.")

    def _unknown(self, name: str, principal: Principal) -> str:
        """Names the readable documents do contain are offered, never used as if they had been meant."""
        words = terms(name)
        near = [e for e in self._graph.entities(principal.groups).values() if words & terms(e.name)]
        near.sort(key=lambda e: (-e.mention_count, e.name))
        similar = list(dict.fromkeys(e.name for e in near))[:MAX_SIMILAR]
        known = f" Similar names that do occur: {', '.join(similar)}." if similar else ""
        return f"The documents found do not mention “{name}”.{known}"

    # ---------- facts ----------
    def _verdict(self, draft: Draft, walker: Walker) -> str | None:
        verdict = walker.verdict()
        if verdict is None or not draft.add_assertion(verdict[1]):
            return None
        return f"{'Yes' if verdict[0] else 'No'}. {draft.render(draft.claims[-1])}"

    def _chains(self, draft: Draft, walker: Walker) -> str | None:
        found = walker.solve()
        ends = found.ends
        if not ends:
            return None
        if found.unclear:
            return self._holders(draft, ends)
        if all(len(s.steps) == 1 and s.bridge is None for _, s in ends):
            for _, state in ends:
                a, entered_at_object = state.steps[0]
                draft.add_assertion(a, object_first=entered_at_object)
            return " ".join(map(draft.render, draft.claims)) or None
        top = len(ends[0][1].steps)
        ends = [(e, s) for e, s in ends if len(s.steps) == top]
        lines: list[str] = []
        cited: list[tuple[str, str]] = []
        told: set[str] = set()
        for _, state in ends:
            if not self._steps(draft, state, lines, cited, told):
                draft.claims.clear()
                draft.stated.clear()
                return None
        names = ", ".join(walker.name(e) for e, _ in ends)
        draft.add(f"Answer: {names}", "inferred", list(dict.fromkeys(cited)))
        return "\n".join([draft.render(draft.claims[-1]), *lines])

    @staticmethod
    def _holders(draft: Draft, ends: list[tuple[str, State]]) -> str | None:
        """Several answers to "who is it now": each with its source and the dates there, for the reader to judge."""
        lines = []
        for _, state in ends:
            a, entered_at_object = state.steps[0]
            draft.sources.add_assertion(a)
            if not draft.add_assertion(a, object_first=entered_at_object):
                continue
            claim = draft.claims[-1]
            source = next(c for c in draft.citations if c.n == claim.citations[0])
            wording = f", in the words “{a.raw_predicate}”" if is_next(a) else ""
            dates = list(dict.fromkeys(DAY.findall(source.quote)))[:3]
            dated = f" The passage mentions {', '.join(dates)}." if dates else ""
            lines.append(f"{len(lines) + 1}. {draft.render(claim)} Source: {source.document_title}{wording}.{dated}")
        if len(lines) < 2:
            return lines[0] if lines else None
        return "\n".join(["The documents name more than one and do not make clear which is current:", *lines])

    @staticmethod
    def _steps(draft: Draft, state: State, lines: list[str], cited: list[tuple[str, str]], told: set[str]) -> bool:
        def line() -> None:
            claim = draft.claims[-1]
            lines.append(f"Step {len(lines) + 1}: {draft.render(claim)}")
            cited.extend((c.chunk_id, c.quote) for c in draft.citations if c.n == claim.citations[0])

        if state.bridge and state.bridge[1] not in told:
            told.add(state.bridge[1])
            if not draft.add(f"“{' '.join(state.bridge[1].split())}”", "explicit", [state.bridge]):
                return False
            line()
        for a, entered_at_object in state.steps:
            if a.id in told:
                continue
            told.add(a.id)
            if not draft.add_assertion(a, object_first=entered_at_object):
                return False
            line()
        return True

    # ---------- themes ----------
    def _themes(
        self, draft: Draft, communities: list[Community], principal: Principal, question: Question, *, focused: bool
    ) -> str | None:
        """One cited fact per community: the one closest to the question. `focused` leaves out facts that share nothing
        with the question. Only evidence listed in the returned communities or chunks is cited, so it can be opened."""
        members = {e for c in communities for e in c.entity_ids}
        open_chunks = {c.chunk.id for c in draft.result.chunks}
        facts = self._graph.assertions(principal.groups, entity_ids=members) if members else []
        wanted = question.attributes
        lines: list[str] = []
        told: set[str] = set()
        for community in communities:
            listed = set(community.evidence_ids)
            options = []
            for a in facts:
                evidence = [e for e in a.evidence if e.id in listed]
                if a.id in told or not evidence:
                    continue
                evidence += [e for e in a.evidence if e.id not in listed and e.chunk_id in open_chunks]
                shared = len(wanted & terms(f"{statement(a)} {evidence[0].quote}"))
                if shared * 2 >= len(wanted) or not focused:
                    options.append(
                        (-shared, a.relation == "OTHER", -a.support, a.id, a.model_copy(update={"evidence": evidence}))
                    )
            for *_, a in sorted(options, key=lambda o: o[:4]):
                draft.sources.add_assertion(a)
                if draft.add_assertion(a):
                    told.add(a.id)
                    lines.append(f"{len(lines) + 1}. {community.title}: {draft.render(draft.claims[-1])}")
                    break
            if len(lines) == MAX_THEMES:
                break
        if not lines:
            return None
        return ("Facts related to the question:\n" if focused else "Main themes in the documents:\n") + "\n".join(lines)

    # ---------- sentences chosen by the answer model ----------
    def _beside_the_point(self, draft: Draft, question: Question) -> bool:
        """Sentences that the rules chose for their words, and that the model finds to be about something else."""
        if self._judge is None:
            return False
        if _YES_NO.match(question.text) and all(_HEARSAY.search(c.quote) for c in draft.citations):
            return True  # "the talk is that X will buy Y" does not answer whether X owns Y
        quotes = []
        for c in draft.citations:
            text = draft.sources.by_id[c.chunk_id].text or c.quote
            before = sentences(text[: max(text.find(c.quote), 0)])[-1:]  # "The price was 12 million." after who bought whom
            quotes += [f"{c.document_title}: {c.quote}", f"{c.document_title}: {' '.join([*before, c.quote])}"]
        wordings = [without_context(question.text), *draft.result.alternatives[:JUDGED_WORDINGS]]
        return bool(quotes) and max(float(self._judge.scores(w, quotes).max()) for w in wordings) < JUDGE_VETO

    def _judged(self, draft: Draft, question: Question, walker: Walker | None, topic: frozenset[str]) -> bool:
        """The rules want the words of the question; the model knows other words for them. It may only choose among sentences that
        are about the named thing, hold the kind of answer asked for, and speak of the year asked about."""
        if (
            self._judge is None
            or _NOT_BY_LIKENESS.search(question.text)
            or _YES_NO.match(question.text)
            or last_clause(question.text)
        ):
            return False
        sources = draft.sources
        best = [c.chunk.id for c in draft.result.chunks[:JUDGED_PASSAGES]]
        backwards = walker.backwards() if walker else set()  # "Who did X buy?" is not answered by who bought X
        pieces = [
            (c, s)
            for c, s in dict.fromkeys(sources.trusted_sentences())
            if c in best and not any(c == chunk and (q in s or s in q) for chunk, q in backwards)
        ]
        stated = Stated(question, walker, topic)
        subjects = question.forms
        if not subjects and walker:
            subjects = {name_form(n) for i in topic if (e := walker.entities.get(i)) for n in (e.name, *e.aliases)}
        opening = {c.chunk.document_id: c.chunk.text.split("\n")[0][:120] for c in draft.result.chunks if c.chunk.ordinal == 0}
        on_topic = self._on_topic(draft, question, best)
        years = set(re.findall(r"\b(?:1[5-9]|20)\d\d\b", question.text))
        pieces = pieces[:JUDGED_SENTENCES]
        whole = [
            with_lead(sources.by_id[c].text, pieces[n - 1][1] if n and pieces[n - 1][0] == c else None, s)
            for n, (c, s) in enumerate(pieces)
        ]
        allowed = []
        for n, (chunk, s) in enumerate(pieces):
            x = sources.by_id[chunk]
            first = opening.get(x.document_id, "")
            if (
                asks_something(s)
                or _UNTOLD.search(s)
                or len(s.split()) < 3
                or not fits_expected(s, question)
                or denies(s, question)
            ):
                continue
            if subjects and not any(name in squash(whole[n]) for name in subjects) and not stated.is_about(x, s, subjects, first):
                continue
            if years and not years & set(re.findall(r"\d{4}", f"{x.document_title} {x.section} {first} {x.text or s}")):
                continue
            if question.names and question.attributes and not _shares(question.attributes, whole[n], NAMED_SHARE):
                continue  # about the named thing, but nothing of what is asked about it
            if question.names and not stated.by(whole[n], any(name in squash(whole[n]) for name in subjects)):
                continue  # "a founding member since 2014" does not say when it was founded
            if on_topic[chunk] > 0:
                allowed.append(n)
        if not allowed:
            return False
        shown = [f"{sources.by_id[c].document_title}: {whole[n]}" for n, (c, _) in enumerate(pieces)]
        scores = self._judge.scores(without_context(question.text), shown)
        for other in draft.result.alternatives[:JUDGED_WORDINGS]:
            likely = np.argsort(-scores, kind="stable")[:JUDGED_AGAIN]
            scores[likely] = np.maximum(scores[likely], self._judge.scores(other, [shown[i] for i in likely]))
        # It tells "planted" from "cut" badly when the question says "harvested"; the list of like words does better.
        acts = frozenset(t for w in content_terms(question.text) if has_other_words(w) for t in terms(w))
        if acts:
            scores = scores + [SAYS_SO * _shares(acts, s) for _, s in pieces]
        ranked = sorted(allowed, key=lambda i: (-scores[i], i))
        best, top = ranked[0], float(scores[ranked[0]])
        # A short or clumsy question gets low scores all round. Then a sentence far above all others, of any kind, is still the one.
        rest = [float(scores[i]) for i, s in enumerate(whole) if i != best and s not in whole[best] and whole[best] not in s]
        alone = top >= JUDGE_ALONE and len(rest) >= 3 and top - max(rest) >= JUDGE_GAP and not question.names
        sure = top >= JUDGE_MIN and on_topic[pieces[best][0]] >= ON_TOPIC
        if not sure and not alone:
            return False
        for i in ranked[: JUDGED_QUOTES if sure else 1]:
            if i == best or (scores[i] >= max(JUDGE_MIN, top - JUDGE_MARGIN) and on_topic[pieces[i][0]] >= ON_TOPIC):
                chunk, s = pieces[i][0], with_subject(sources.by_id[pieces[i][0]].text, whole[i])
                if not any(s in c.quote or c.quote in s for c in draft.citations):
                    draft.add(f"“{' '.join(s.split())}”", "explicit", [(chunk, s)])
        return bool(draft.claims)

    @staticmethod
    def _on_topic(draft: Draft, question: Question, passages: list[str]) -> dict[str, float]:
        """How far each passage speaks about the thing asked about, in any sentence, the heading or the title: 0 to 1. Words for which there are
        others (harvest, cut) do not count: "when to harvest wheat" is not answered by when rice is harvested."""
        words = {t for w in content_terms(question.text) if w not in _NO_TOPIC and not has_other_words(w) for t in terms(w)}
        words = words or set(question.attributes)
        found = draft.sources.by_id
        texts = {
            c: terms(f"{found[c].document_title} {found[c].section or ''} {found[c].text or ''}") for c in passages if c in found
        }
        held = {
            c: {t for t in words if t in own or len(t) > 2 and any(w.endswith(t) and len(w) > len(t) + 2 for w in own)}
            for c, own in texts.items()
        }
        seen = Counter(t for own in held.values() for t in own)
        weight = {t: math.log(1 + (len(texts) + 1) / (1 + seen[t])) for t in words}
        whole = sum(weight.values()) or 1.0
        return {c: sum(weight[t] for t in own) / whole for c, own in held.items()}

    # ---------- sentences ----------
    def _extract(
        self, draft: Draft, sources: Sources, question: Question, walker: Walker | None, topic: frozenset[str]
    ) -> str | None:
        """Quote the sentences that answer the question; return the reason when there are none."""
        nothing = "The documents found do not state what the question asks."
        pieces = [(rank, c, s) for rank, (c, s) in enumerate(dict.fromkeys(sources.trusted_sentences()))]
        backwards = walker.backwards() if walker else set()
        pieces = [(r, c, s) for r, c, s in pieces if not any(c == chunk and (q in s or s in q) for chunk, q in backwards)]
        if not pieces:
            return nothing
        cover = Coverage(question, [s for _, _, s in pieces])
        names = question.forms
        # A document that is headed by a name is about it on every page.
        opening = {c.chunk.document_id: c.chunk.text.split("\n")[0][:120] for c in draft.result.chunks if c.chunk.ordinal == 0}
        texts = {
            c: " ".join([x.document_title, opening.get(x.document_id, ""), x.text or "", *x.quotes])
            for c, x in sources.by_id.items()
        }
        about = {c for c, text in texts.items() if any(n in squash(text) for n in names)}
        years = {c: terms(" ".join(re.findall(r"\b(?:1[5-9]|20)\d\d\b", text))) for c, text in texts.items()}
        renaming = bool(
            _RENAMING.search(question.text) and _OTHER_TIME.search(question.text) or _CHANGE_OF_NAME.search(question.text)
        )
        exact = question.expects in ("when", "number")

        # "Does X belong to Y?" is about X; a sentence on Y alone says nothing.
        subject = None
        if _YES_NO.match(question.text) and question.links:
            subject = squash(min((x.matched_text for x in question.links), key=question.text.find))

        stated = Stated(question, walker, topic)
        subjects = names
        if not names and walker:
            held = [walker.entities[i] for i in topic if i in walker.entities]
            subjects = {name_form(n) for e in held for n in (e.name, *e.aliases)}
        scored: list[tuple[float, str, str]] = []
        denied = False
        on_topic = {} if names else self._on_topic(draft, question, list(sources.by_id))
        for rank, chunk_id, s in pieces:
            named = any(n in squash(s) for n in names)
            x = sources.by_id[chunk_id]
            if squash(s) in {*names, squash((x.section or "").split(" > ")[-1]), squash(x.document_title)}:
                continue  # a heading
            if on_topic.get(chunk_id, 1.0) < ON_TOPIC:
                continue
            if renaming:
                if named and _RENAMED.search(s):
                    scored.append((1 / (1 + rank), chunk_id, s))
                continue
            if (
                names
                and not named
                and (
                    chunk_id not in about
                    or cover.nested
                    or _PLACED.search(without_affiliations(s))
                    or (exact and foreign_names(s, names))
                )
            ):
                continue  # it speaks about something else
            if exact and not named and not introduced(x, s, names, opening.get(x.document_id, "")):
                continue
            if s.rstrip("”\"' ").endswith("?"):
                continue  # a question states nothing
            if (
                subjects
                and not any(n in squash(s) for n in subjects)
                and not stated.is_about(x, s, subjects, opening.get(x.document_id, ""))
            ):
                continue
            if subject and subject not in squash(s):
                continue
            if not subject and not cover.nested and not renaming and not stated.by(s, named):
                continue
            said = re.findall(r"\b(?:1[5-9]|20)\d\d\b", s)
            if question.dated_event and question.at and said and question.at[:4] not in said:
                continue  # the same kind of event, in another year
            # The unknown itself has to be in the sentence when the question has several parts; else it is only a good sign.
            holds = walker.holds_wanted(s) if walker else False
            if cover.nested and walker and not holds and not exact:
                continue
            fits = fits_expected(s, question)
            score = cover.share(s) + 0.3 * named + 0.3 * (question.expects is not None and fits) + 0.1 / (1 + rank)
            score += 0.5 * cover.says_main(s) + 0.3 * holds
            if not cover.enough(s, years[chunk_id] | stated.title_words) or not (named or question.attributes):
                continue
            if denies(s, question):
                denied = True
            elif fits or not exact:
                scored.append((score, chunk_id, s))
        if not scored:
            return "The documents say that what the question assumes is not the case." if denied else nothing
        limit = MAX_LIST if wants_list(question.text) else MAX_SENTENCES
        scored.sort(key=lambda item: -item[0])
        chosen = [item for item in scored if item[0] >= KEEP_RATIO * scored[0][0]]
        seen: set[str] = set()
        for _, chunk_id, s in chosen:
            if len(seen) == limit:
                break
            if squash(s) in seen:
                continue
            seen.add(squash(s))
            s = with_subject(sources.by_id[chunk_id].text, s)
            draft.add(f"“{' '.join(s.split())}”", "explicit", [(chunk_id, s)])
        return None if draft.claims else nothing


def without_context(question: str) -> str:
    """Without the earlier question that the conversation put behind this one to search with: "who sells it? (Who made X?)"."""
    return re.sub(r"\s+\([^()]*\?\)$", "", question)


def asks_something(sentence: str) -> bool:
    return sentence.rstrip("*_”\"' ").endswith("?")


def _shares(wanted: frozenset[str], sentence: str, part: float = 0.0) -> bool:
    """One of the words asked about, or another word for it; with `part`, at least that share of them."""
    held = terms(sentence)
    found = sum(t in held or any(terms(w) & held for w in synonyms(t)) for t in wanted)
    return found > 0 and found >= part * len(wanted)


def introduced(source: Source, sentence: str, names: set[str], opening: str) -> bool:
    """A number or a date without a name belongs to what was named before it, not to what the passage turns to later."""
    text = source.text or ""
    before = squash(f"{source.document_title} {source.section or ''} {opening} {text[: max(text.find(sentence), 0)]}")
    return not names or source.text is None or any(n in before for n in names)


_LEANS = re.compile(
    r"[-*• ]*(?:It|He|She|They|This|That|These|Those|But|And|So|Its|His|Her|Their|Yes|No|For|About|From|Only|At|In|After|Before|Once|Then)\b"
)


def with_lead(text: str | None, before: str | None, sentence: str) -> str:
    """The sentence with the one before it when it says little alone: "It comes from ...", or the answer under a question."""
    if text is None or before is None:
        return sentence
    asked = before.rstrip("*_”\"' ").endswith("?")
    if not asked and not _LEANS.match(sentence) and len(sentence.split()) > 6:
        return sentence
    start = text.find(before)
    end = text.find(sentence, start + len(before)) if start >= 0 else -1
    whole = text[start : end + len(sentence)] if end >= 0 else sentence
    near = end >= 0 and not text[start + len(before) : end].strip(" \n*_#-") and (asked or "\n\n" not in text[start:end])
    return whole if near and len(whole) <= MAX_QUOTE else sentence


def with_subject(text: str | None, sentence: str) -> str:
    """ "It made them." says nothing alone: begin the quote at the sentence that names who "it" is."""
    if text is None or not re.match(r"(?:It|He|She|They|This|These)\b", sentence):
        return sentence
    start = text.find(sentence)
    pieces = sentences(text[: max(start, 0)].rsplit("\n\n", 1)[-1])
    for piece in reversed(pieces[-MAX_LEAD:]):
        longer = text[text.rfind(piece, 0, start) : start + len(sentence)]
        if len(longer) > MAX_QUOTE:
            break
        if re.search(r"(?<=\s)[A-Z]\w+", piece):
            return longer
    return sentence


def without_affiliations(sentence: str) -> str:
    """The sentence without the employers of the people it names after the first one."""
    first = re.search(r"(?<=[a-z] )[A-Z]", sentence)
    return _AFFILIATION.sub(lambda m: m[1] if first and m.start() > first.start() else m[0], sentence)


_OWN_VOICE = re.compile(r"\b(?:we|our|ours|us|my|I)\b(?!-)")
_THE_NAME = re.compile(r"\b[Tt]he ([A-Z]\w+)")  # "the Authority" for the Northlight Grid Authority
_POINTS_BACK = re.compile(
    r"\b(?:it|its|they|their|them|he|she|his|her|him|this|these|[Tt]he (?:company|firm|business|group|maker|start-?up|organi[sz]ation"
    r"|agency|regulator|charity|foundation|institute|institution|laboratory|lab|university|school|hospital|museum|club|team|council"
    r"|board|project|programme|program|product|platform|system|software|device|machine|site|plant|event|conference|book|report|paper"
    r"|author|founder))\b",
    re.I,
)


class Stated:
    """Does a sentence state the relation or the title that the question asks for, and not merely share words with it?"""

    def __init__(self, question: Question, walker: Walker | None, topic: frozenset[str] = frozenset()):
        names = [m.span() for n in question.forms for m in re.finditer(re.escape(n.strip()), question.text, re.I)]
        asks = read_asks(question.text, names, question.expects == "when") if question.links or question.names else []
        # A number ("5,800 staff") and a description need no relation word.
        self.ask = asks[0] if len(asks) == 1 and question.expects in ("who", "when", "where") else None
        self.walker, self.linked = walker, question.linked_ids or topic
        self.seeks_name = question.expects == "who"
        self.asked_words = {w for w in re.findall(r"[a-z]{4,}", question.text)}  # "the inquiry" when an inquiry was asked about
        title = _CHIEF.search(question.text)
        word = next(filter(None, title.groups())).lower() if title else ""
        self.title_words = terms(title[0]) if title else set()  # every sentence kept has the title, in some wording
        self.title = re.compile(rf"\b(?:{_OFFICERS.get(word, word)})\b", re.I) if title else None

    def by(self, sentence: str, named: bool) -> bool:
        if self.title and not self.title.search(sentence):
            return False
        if (self.title or self.ask) and not named and self._of_another(sentence):
            return False
        if self.ask is None or self.title:
            return True
        said = re.search(rf"\b{re.escape(self.ask.words)}\b", sentence, re.I)
        return any(expresses(sentence, r) for r in self.ask.ends) or bool(said and self.ask.words.lower() != "found")

    def is_about(self, source: Source, sentence: str, names: set[str], opening: str) -> bool:
        """Whose fact is a sentence without the asked name? "Our" is the author's, so the document has to be headed by the name.
        Otherwise it must point back ("it", "the company"), and the thing of that kind named last before it must be the asked one."""
        words = {w for n in names for w in n.split()}
        nouns = {m[1].lower() for m in re.finditer(r"\b[Tt]he (\w+)", sentence)} & (words | self.asked_words)
        again = bool(nouns)  # "the brewery" for Pell Street Brewery: only another brewery in between could be meant instead
        if not again and self._of_another(sentence):
            return False
        text = source.text or ""
        pieces = sentences(text[: max(text.find(sentence), 0)], source.kind)
        headings = [source.section or "", source.document_title, opening]
        if _OWN_VOICE.search(sentence):
            return any(n in squash(h) for h in headings for n in names)
        row = ": " in sentence and ";" in sentence
        if not row and not _POINTS_BACK.search(sentence):
            if not again and any(m[1].lower() not in words for m in _THE_NAME.finditer(sentence)):
                return False  # "The Trust still owns the quays"
            follows = not self.seeks_name and bool(pieces) and any(n in squash(pieces[-1]) for n in names)
            if not (again or follows or _THE_NAME.search(sentence)):
                return False
        for before in [*reversed(pieces), *headings]:
            if any(n in squash(before) for n in names):
                return True
            if self._of_another(before) and (not again or nouns & set(squash(before).split())):
                return False
        return again  # the passage is about the asked thing, and nothing else of its kind came before

    def _of_another(self, sentence: str) -> bool:
        """It names another thing of the same kind and not the one asked about: "Role: CFO; Organisation: Birch"."""
        if self.walker is None:
            return False
        kinds = {self.walker.entities[i].type for i in self.linked if i in self.walker.entities}
        return any(e.type in kinds and e.id not in self.linked for e in self.walker.named_in(without_affiliations(sentence)))


# Words for what a thing costs; the question rarely uses the word of the source.
_SAME_SENSE = [frozenset(terms("pay paid pays price priced cost costs worth value valued sum purchase"))]


class Coverage:
    """Do sentences speak about what is asked, not only about the entity that is asked about?"""

    def __init__(self, question: Question, pieces: list[str]):
        self.q = question
        frequency = Counter(t for s in pieces for t in terms(s))
        self.wanted = terms(question.text)
        self.rarity = {t: math.log(1 + len(pieces) / (1 + frequency[t])) + 0.1 for t in self.wanted}
        self.whole = sum(self.rarity.values()) or 1.0
        # A year is often said once, in the heading or the title, and not in the sentence.
        self.weight = {t: self.rarity.get(t, 1.0) * (0.5 if t.isdigit() else 1.0) for t in question.attributes}
        # "Who led the inquiry into the loss of control?": the inquiry has to be there, what it was into less so.
        if detail := re.search(r"\b(?:into|about|regarding|concerning|during)\b(.*)", question.text, re.I):
            self.weight = {t: w * (0.5 if t in terms(detail[1]) else 1.0) for t, w in self.weight.items()}
        clause = last_clause(question.text)
        main = question.text[: clause.end(1)] if clause else question.text
        names = [m.span() for n in question.names for m in re.finditer(re.escape(n), question.text)]
        asks = read_asks(question.text, names, False)
        trailing = [a.words for a in asks if a.trailing]
        self.main = terms(" ".join([main, *trailing])) & question.attributes
        self.nested = clause is not None or len(asks) > 1
        self.relations = intents_of(main)

    def share(self, sentence: str) -> float:
        return sum(self.rarity[t] for t in terms(sentence) & self.wanted) / self.whole

    def says_main(self, sentence: str) -> bool:
        return any(expresses(sentence, r) for r in self.relations)

    def enough(self, sentence: str, given: set[str]) -> bool:
        """Half of the question's content words, and half of those in its main clause: "Who runs the firm that made X?"
        is not answered by a sentence on who made X. A relation is covered by any wording of it ("bought", "acquired")."""
        if self.nested and self.relations and not self.says_main(sentence):
            return False
        # "found" is the stem of "founded" too: a word that asks for a relation counts only where the relation is meant.
        asking = {t for r in self.q.intents for t in self.q.attributes if expresses_term(self.q, t, r)} & {"found"}
        present = (terms(sentence) - asking) | given
        present |= {t for t in self.q.attributes for family in _SAME_SENSE if t in family and family & present}
        present |= {
            t for r in self.q.intents if expresses(sentence, r) for t in self.q.attributes if expresses_term(self.q, t, r)
        }
        return all(
            sum(self.weight[t] for t in part if t in present) >= MIN_ATTRIBUTE_COVERAGE * sum(self.weight[t] for t in part)
            for part in (self.q.attributes, self.main)
        )


def expresses_term(question: Question, term: str, relation: str) -> bool:
    """Is this question term the word that asks for the relation?"""
    return any(term in terms(word) and expresses(word, relation) for word in question.text.replace("?", " ").split())


def denies(sentence: str, question: Question) -> bool:
    """The sentence negates the very thing a wh-question takes for granted."""
    if _YES_NO.match(question.text) or re.search(r"\b(?:not|never|no)\b|n['’]t\b", question.text, re.I):
        return False
    return any(terms(m.group(1)) & question.attributes for m in _NEGATED.finditer(sentence))


def _mentions(texts: list[str], name: str) -> bool:
    """The whole name, or its words in order with at most two other capitalised words in between ("Ann B. Lee").
    Its words scattered over a passage prove nothing: "Acme Systems" is not "the systems of Acme Tools"."""
    flat = squash(name)
    if any(flat in squash(t) for t in texts):
        return True
    words = re.findall(r"\w+", name)
    if len(words) < 2:
        return False
    spaced = re.compile(r"\b" + r"\W{1,3}(?:[A-Z]\w*\W{1,3}){0,2}".join(map(re.escape, words)) + r"\b")
    return any(spaced.search(t) for t in texts)


def missing_name(question: Question, result: RetrievalResult, sources: Sources) -> str | None:
    """The first name in the question that nothing retrieved contains."""
    texts = [s for _, s in sources.trusted_sentences()] + [x.document_title for x in sources.by_id.values()]
    texts += [f"{a.subject}\n{a.object}" for a in known_assertions(result)]
    for name in question.names:
        if _mentions(texts, name):
            continue
        # A linked name may be written differently in the evidence (alias, small typo). Linking a part is not enough:
        # what is left of the name then has to be a name in the evidence as well.
        rest = squash(name)
        for link in sorted(question.links, key=lambda x: -len(x.matched_text)):
            if rest.strip() and rest in squash(link.matched_text):
                rest = " "
            rest = rest.replace(squash(link.matched_text), " ")
        if rest.strip():
            return name
    return None
