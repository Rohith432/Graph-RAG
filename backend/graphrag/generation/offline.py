"""Answers made of verbatim sentences and templated assertion statements. Deterministic, no model."""

from __future__ import annotations

import math
from collections import Counter

from ..config import Settings
from ..interfaces import GraphStore
from ..models import Answer, Assertion, Community, GraphPath, Principal, RetrievalResult
from ..ontology import RELATIONS
from .draft import Draft, weak_evidence
from .evidence import Sources, known_assertions, pack
from .statements import INVERTED, asked_side, expresses, statement
from .text import Question, fits_expected, read_question, sentences, squash, terms

MAX_SENTENCES = 4
MAX_THEMES = 5
# Share of the question's content words (rarity-weighted, names excluded) that the chosen evidence has to cover.
MIN_ATTRIBUTE_COVERAGE = 0.5
# A later sentence must be nearly as good as the best one to be worth reading.
KEEP_RATIO = 0.7


class OfflineGenerator:
    name = "offline-extractive"

    def __init__(self, settings: Settings, graph: GraphStore):
        self._settings, self._graph = settings, graph

    def answer(self, result: RetrievalResult, principal: Principal) -> Answer:
        sources = Sources(result)
        draft = Draft(result, sources, self.name)
        reason = weak_evidence(result, self._settings)
        if reason:
            return draft.abstain(reason)
        question = read_question(result.question, result.entities)
        if result.mode == "global" and result.communities:
            text = self._themes(draft, result.communities, principal, question)
            if text:
                return draft.finish(self._graph, principal, question, text)
        if missing_names(question, result, sources):
            return draft.abstain("The documents found do not mention something the question names.")
        if result.mode == "multi_hop":
            path = best_path(result.paths, question)
            text = self._steps(draft, path, question) if path else None
            if text:
                return draft.finish(self._graph, principal, question, text)
        if not self._extract(draft, result, sources, question):
            return draft.abstain("The documents found do not state what the question asks.")
        return draft.finish(self._graph, principal, question)

    def _themes(self, draft: Draft, communities: list[Community], principal: Principal, question: Question) -> str | None:
        chosen = communities[:MAX_THEMES]
        members = {e for c in chosen for e in c.entity_ids}
        by_evidence: dict[str, Assertion] = {}
        for a in self._graph.assertions(principal.groups, entity_ids=members) if members else []:
            for e in a.evidence:
                by_evidence[e.id] = a
        evidence_text = [e.quote for a in by_evidence.values() for e in a.evidence]
        evidence_text += [a.subject + " " + a.object for a in by_evidence.values()]
        evidence_text += [c.chunk.text for c in draft.result.chunks]
        linked = [squash(link.matched_text) for link in question.links]
        if any(not _mentions(evidence_text, n) for n in question.names if not any(squash(n) in x for x in linked)):
            return None
        lines: list[str] = []
        told: set[str] = set()
        for community in chosen:
            facts = {by_evidence[i].id: by_evidence[i] for i in community.evidence_ids if i in by_evidence}
            picked = [a for a in facts.values() if a.id not in told][:2]
            start = len(draft.claims)
            for a in picked:
                told.add(a.id)
                draft.sources.add_assertion(a)
                draft.add_assertion(a)
            if len(draft.claims) > start:
                lines.append(f"{len(lines) + 1}. {community.title}: " + " ".join(map(draft.render, draft.claims[start:])))
        return "Main themes in the documents:\n" + "\n".join(lines) if lines else None

    def _steps(self, draft: Draft, path: GraphPath, question: Question) -> str | None:
        lines, cited = [], []
        for here, a in zip(path.entity_ids, path.assertions, strict=False):
            if not draft.add_assertion(a, object_first=a.object_id == here):
                draft.claims.clear()
                return None
            lines.append(f"Step {len(lines) + 1}: {draft.render(draft.claims[-1])}")
            cited.append((a.evidence[0].chunk_id, a.evidence[0].quote))
        if len(lines) < 2:
            return lines[0] if lines else None
        first, last = path.entities[0], path.entities[-1]
        between = ", ".join(path.entities[1:-1])
        ends = [path.entity_ids[0] in question.linked_ids, path.entity_ids[-1] in question.linked_ids]
        if ends[1] and not ends[0]:
            first, last = last, first
        text = f"{first} is connected to {last} through {between}"
        draft.add(text, "inferred", cited)
        return "\n".join([*lines, "Result: " + draft.render(draft.claims[-1])])

    def _extract(self, draft: Draft, result: RetrievalResult, sources: Sources, question: Question) -> bool:
        blocks, assertions = pack(result, sources, self._settings.context_tokens)
        pieces = [
            (rank, b.source.chunk_id, s)
            for rank, b in enumerate(blocks)
            for part in b.parts
            for s in sentences(part, b.source.kind)
        ]
        pieces = list({(c, s): (r, c, s) for r, c, s in reversed(pieces)}.values())[::-1]
        frequency = Counter(t for _, _, s in pieces for t in terms(s))
        wanted = terms(question.text)
        rarity = {t: math.log(1 + len(pieces) / (1 + frequency[t])) + 0.1 for t in wanted}
        whole = sum(rarity.values()) or 1.0

        facts = [a for a in assertions if answers(a, question)]
        # "Who acquired X?" and "What did X acquire?" ask about different ends of the relation.
        on_side = [a for a in facts if _on_side(a, question)]
        if facts and not on_side and _wrong_side(facts, question):
            return False
        facts = on_side or facts
        quotes = [(e.chunk_id, e.quote) for a in facts for e in a.evidence]
        names = [squash(link.matched_text) for link in question.links] + [squash(link.entity.name) for link in question.links]

        scored = []
        for rank, chunk_id, s in pieces:
            flat = squash(s)
            score = sum(rarity[t] for t in terms(s) & wanted) / whole
            score += 0.3 * any(n in flat for n in names)
            score += 0.4 * any(c == chunk_id and (q in s or s in q) for c, q in quotes)
            score += 0.3 * (question.expects is not None and fits_expected(s, question))
            score += 0.1 / (1 + rank)
            scored.append((score, chunk_id, s))
        scored.sort(key=lambda item: -item[0])

        chosen = [item for item in scored[: MAX_SENTENCES * 3] if item[0] >= KEEP_RATIO * scored[0][0]] if scored else []
        # Dates and numbers are recognisable, so an answer without one is no answer. Names and places are not reliably so.
        if question.expects in ("when", "number"):
            chosen = [item for item in scored if fits_expected(item[2], question) and self._covers([item[2]], question, rarity)]
            facts = [a for a in facts if fits_expected(statement(a), question)]
        # When one sentence covers the question alone, sentences that only share the entity's name are noise.
        direct = [item for item in chosen if self._covers([item[2]], question, rarity)]
        chosen = direct or ([] if facts else chosen)
        texts = [s for _, _, s in chosen[:MAX_SENTENCES]]
        if not facts and not self._covers(texts, question, rarity):
            return False

        told: set[tuple[str, str]] = set()
        for a in facts[: 2 if question.expects else 3]:
            subject_asked = a.subject_id in question.linked_ids
            if draft.add_assertion(a, object_first=not subject_asked and a.object_id in question.linked_ids):
                told |= {(e.chunk_id, e.quote) for e in a.evidence}
        room = MAX_SENTENCES - len(draft.claims) if not facts else min(1, MAX_SENTENCES - len(draft.claims))
        seen: set[str] = set()
        for _, chunk_id, s in chosen:
            if room <= 0:
                break
            # A short quote that is the whole evidence of a statement adds nothing; a longer sentence around it may.
            if squash(s) in seen or any(c == chunk_id and q in s and len(s) < len(q) + 20 for c, q in told):
                continue
            if draft.add(f"“{' '.join(s.split())}”", "explicit", [(chunk_id, s)]):
                seen.add(squash(s))
                room -= 1
        return bool(draft.claims)

    @staticmethod
    def _covers(texts: list[str], question: Question, rarity: dict[str, float]) -> bool:
        """Do these sentences speak about what is asked, not only about the entity that is asked about?"""
        if not texts:
            return False
        joined = " ".join(texts)
        present = terms(joined)
        # A relation counts as covered when any wording of it appears ("bought" for "acquired").
        synonyms = {
            t for r in question.intents if expresses(joined, r) for t in question.attributes if expresses_term(question, t, r)
        }
        weight = {t: rarity.get(t, 1.0) for t in question.attributes}
        covered = sum(w for t, w in weight.items() if t in present or t in synonyms)
        return covered >= MIN_ATTRIBUTE_COVERAGE * sum(weight.values())


def expresses_term(question: Question, term: str, relation: str) -> bool:
    """Is this question term the word that asks for the relation?"""
    return any(term in terms(word) and expresses(word, relation) for word in question.text.replace("?", " ").split())


def _mentions(texts: list[str], name: str) -> bool:
    """The whole name, or all of its words within one passage."""
    flat, words = squash(name), terms(name)
    return any(flat in squash(t) or (len(words) > 1 and words <= terms(t)) for t in texts)


def missing_names(question: Question, result: RetrievalResult, sources: Sources) -> bool:
    texts = [p for s in sources.by_id.values() for p in ([s.text] if s.text is not None else s.quotes)]
    texts += [f"{a.subject} {a.object}" for a in known_assertions(result)]
    for name in question.names:
        # A linked name may be written differently in the evidence (alias, small typo): then the entity has to be there.
        linked = [
            link.entity
            for link in question.links
            if squash(name) in squash(link.matched_text) or squash(link.matched_text) == squash(name)
        ]
        forms = [name, *(f for e in linked for f in (e.name, *e.aliases))]
        if not any(_mentions(texts, f) for f in forms):
            return True
    return False


def answers(a: Assertion, question: Question) -> bool:
    """Is this the relation asked for, about an entity the question names, and is it all the question asks?"""
    if a.relation not in question.intents or not {a.subject_id, a.object_id} & question.linked_ids:
        return False
    text = f"{statement(a)} {' '.join(e.quote for e in a.evidence)}"
    present = terms(text)
    rest = [t for t in question.attributes if t not in present and not expresses_term(question, t, a.relation)]
    return len(rest) * 2 <= len(question.attributes)


def _on_side(a: Assertion, question: Question) -> bool:
    for link in question.links:
        if link.entity.id in (a.subject_id, a.object_id):
            side = asked_side(question.text, link.matched_text)
            doer = a.object_id if a.relation in INVERTED else a.subject_id
            if side is not None and (link.entity.id == doer) == (side == "subject"):
                return True
    return False


def _wrong_side(facts: list[Assertion], question: Question) -> bool:
    """The question "Who did X acquire?" is not answered by "X was acquired by Y"."""
    sided = any(asked_side(question.text, link.matched_text) for link in question.links)
    return sided and not any(a.relation in INVERTED or RELATIONS[a.relation].symmetric for a in facts)


def best_path(paths: list[GraphPath], question: Question) -> GraphPath | None:
    """The highest-scoring path that covers every word of the question asking for a relation or an attribute."""
    usable = []
    for path in paths:
        if not path.assertions or any(not a.evidence for a in path.assertions):
            continue
        present = terms(" ".join(f"{statement(a)} {a.evidence[0].quote}" for a in path.assertions))
        relations = {a.relation for a in path.assertions}
        open_terms = [
            t for t in question.attributes if t not in present and not any(expresses_term(question, t, r) for r in relations)
        ]
        asked = [t for t in open_terms if any(expresses_term(question, t, r) for r in question.intents)]
        if not asked and len(open_terms) * 2 <= len(question.attributes):
            usable.append((len(set(path.entity_ids) & question.linked_ids), path.score, path))
    return max(usable, key=lambda item: item[:2])[2] if usable else None
