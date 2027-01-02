"""Builds an Answer from claims whose citations have been checked, and attaches conflicts."""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from typing import Literal

from ..config import Settings
from ..interfaces import GraphStore
from ..models import Answer, Assertion, Citation, Claim, Conflict, Principal, RetrievalResult
from .evidence import Sources, known_assertions
from .statements import statement
from .text import Question

ABSTAIN = "I could not find enough evidence in the indexed documents to answer this."
MAX_CONFLICTS_IN_TEXT = 2


class Draft:
    def __init__(self, result: RetrievalResult, sources: Sources, generator: str):
        self.result, self.sources, self.generator = result, sources, generator
        self.claims: list[Claim] = []
        self.citations: list[Citation] = []
        self.dropped = 0
        self.stated: dict[str, Assertion] = {}

    def check(self, citations: Iterable[tuple[str, str]]) -> list[tuple[str, str]] | None:
        """The citations with their exact original quotes, or None if any of them is not in the retrieved text."""
        exact = [(chunk, self.sources.locate(chunk, quote)) for chunk, quote in citations]
        return [(c, q) for c, q in exact if q is not None] if exact and all(q for _, q in exact) else None

    def add(self, text: str, kind: Literal["explicit", "inferred"], citations: Sequence[tuple[str, str]]) -> bool:
        checked = self.check(citations)
        if checked is None or not text.strip():
            self.dropped += 1
            return False
        numbers = list(dict.fromkeys(self._number(chunk, quote) for chunk, quote in checked))
        self.claims.append(Claim(text=text.strip(), kind=kind, citations=numbers))
        return True

    def add_assertion(self, a: Assertion, *, object_first: bool = False) -> bool:
        """Up to two pieces of evidence, from different documents when there are several, retrieved chunks first."""
        evidence = [e for e in a.evidence if self.sources.trusted_quote(e.chunk_id, e.quote)]
        evidence.sort(key=lambda e: getattr(self.sources.by_id.get(e.chunk_id), "text", None) is None)
        first = {e.document_id: e for e in reversed(evidence)}
        best = [e for e in evidence if first[e.document_id] is e][:2]
        added = self.add(statement(a, object_first=object_first), "explicit", [(e.chunk_id, e.quote) for e in best])
        if added:
            self.stated[a.id] = a
        return added

    def _number(self, chunk_id: str, quote: str) -> int:
        for c in self.citations:
            if c.chunk_id == chunk_id and c.quote == quote:
                return c.n
        s = self.sources.by_id[chunk_id]
        self.citations.append(
            Citation(
                n=len(self.citations) + 1, document_id=s.document_id, document_title=s.document_title,
                chunk_id=chunk_id, page=s.page, section=s.section, quote=quote,
            )
        )  # fmt: skip
        return len(self.citations)

    def render(self, claim: Claim) -> str:
        note = " (inferred by combining sources, not stated in one place)" if claim.kind == "inferred" else ""
        end = claim.text[-1] if claim.text[-1] in ".!?" else "" if claim.text[-1] == "”" else "."
        return f"{claim.text.rstrip('.!?')}{note} {''.join(f'[{n}]' for n in claim.citations)}{end}"

    def abstain(self, reason: str) -> Answer:
        return Answer(
            question=self.result.question, text=ABSTAIN, abstained=True, abstain_reason=reason,
            generator=self.generator, dropped_claims=self.dropped,
        )  # fmt: skip

    def finish(
        self, graph: GraphStore, principal: Principal, question: Question, text: str | None = None, *, listed: bool = False
    ) -> Answer:
        """`text` replaces the default layout (one claim after the other); it must be made of rendered claims.
        `listed`: a quote shows that an item belongs to a list; other facts in the same quote are beside the point."""
        if not self.claims:
            return self.abstain("No statement could be backed by a quote from the retrieved documents.")
        body = text if text is not None else " ".join(map(self.render, self.claims))
        conflicts = self._conflicts(graph, principal, question, listed)
        for conflict in conflicts[:MAX_CONFLICTS_IN_TEXT]:
            known = [a for a in conflict.assertions if a.id in self.stated]
            for a in conflict.assertions:
                self.sources.add_assertion(a)
            start = len(self.claims)
            sides = [a for a in conflict.assertions if a not in known and self.add_assertion(a)][:4]
            if len(known) + len(sides) < 2:  # one side alone is not a conflict the reader can check
                del self.claims[start:]
                continue
            if sides:
                lead = "Sources disagree. Another version: " if known else "Sources disagree: "
                body += f"\n\n{lead}" + " However, ".join(map(self.render, self.claims[start:]))
            else:
                body += "\n\nSources disagree on this."
        # A conflict that was not shown may have left citations nobody uses; numbers must match the text.
        used = {n for c in self.claims for n in c.citations}
        return Answer(
            question=self.result.question, text=body, claims=self.claims, citations=[c for c in self.citations if c.n in used],
            conflicts=conflicts, generator=self.generator, dropped_claims=self.dropped,
        )  # fmt: skip

    def _conflicts(self, graph: GraphStore, principal: Principal, question: Question, listed: bool) -> list[Conflict]:
        """Conflicts about a fact this answer states, or about the relation asked for of an entity in the question."""
        # A whole quoted sentence can hold facts nobody asked about; a claim made from a quote is about its facts.
        quoted = {n for c in self.claims if c.text.startswith("“") for n in c.citations}
        cited: dict[str, list[str]] = {}
        for c in self.citations:
            if c.n not in quoted:
                cited.setdefault(c.chunk_id, []).append(c.quote)
        facts = {(e, a.relation) for a in self.stated.values() for e in (a.subject_id, a.object_id) if e}
        facts |= {(e, r) for e in question.linked_ids for r in question.intents}

        def concerns(a: Assertion, kind: str) -> bool:
            if listed and a.id not in self.stated and kind == "polarity":
                return False
            if any(e.quote in q or q in e.quote for e in a.evidence for q in cited.get(e.chunk_id, ())):
                return a.id in self.stated or not question.intents or a.relation in question.intents
            # A head office in the same city as another one is no conflict: only the end with one value counts.
            ends = {"functional": [a.subject_id], "inverse_functional": [a.object_id]}.get(kind, [a.subject_id, a.object_id])
            return all((e, a.relation) in facts for e in ends if e)

        entities = {e for e, _ in facts} | {e for a in known_assertions(self.result) for e in (a.subject_id, a.object_id) if e}
        return [c for c in graph.conflicts(principal.groups, entities or None) if any(concerns(a, c.kind) for a in c.assertions)]


def weak_evidence(result: RetrievalResult, settings: Settings) -> str | None:
    """Reason to abstain before writing anything. Each signal alone misfires (paraphrase lowers word coverage, short
    questions lower cosine), so both have to be weak when both exist."""
    if not (result.chunks or result.assertions or result.paths or result.communities):
        return "Nothing relevant was found."
    if result.mode == "global" and result.communities:
        return None  # "What are the main themes?" shares no words with any passage
    signals = [
        value < limit
        for value, limit in ((result.top_dense_score, settings.abstain_dense), (result.term_coverage, settings.abstain_coverage))
        if value is not None
    ]
    return "The best passages are only weakly related to the question." if signals and all(signals) else None


def clean_claim(text: str) -> str:
    """Model text without citation marks of its own: only checked citations may look like one."""
    return re.sub(r"\s*\[\s*[CP]?\d+(?:\s*,\s*[CP]?\d+)*\s*\]", "", " ".join(text.split()))
