"""Takes a question apart when one of its parts has to be answered first.

"Who leads the company that makes Kelpie?" -> "Which company makes Kelpie?", and then "Who leads Fennimore Labs?". Only used without
a model and when the whole question found no answer. Each step is an ordinary question with its own search and its own source."""

from __future__ import annotations

import re
from dataclasses import dataclass

from ..generation.chain import ORGS, PEOPLE, kinds_of
from ..models import Answer, Citation, Claim, RetrievalResult

_NOUN = r"[a-z][\w-]*(?:\s+[a-z][\w-]*){0,3}?"
_CLAUSE = re.compile(rf"\bthe\s+({_NOUN})\s+(that|which|who|whose|where)\s+(?=\w)([^?]+?)\s*\??$")
_CHAIN = re.compile(rf"\bthe\s+{_NOUN}\s+(?:of|at|for)\s+(the\s+({_NOUN})\s+(?:of|at)\s+([^?]+?))\s*\??$")
_ROLE = re.compile(
    r"\bthe\s+((?:chief\s+|co-)?(?:maker|owner|operator|founder|author|designer|developer|supplier|parent\s+company|publisher|architect|builder"
    r"|executive|director|head|chair\w*|manager|keeper))\s+of\s+((?:the\s+)?[A-Z][\w'&.-]*(?:\s+(?:of\s+|for\s+|the\s+)*[A-Z0-9][\w'&.-]*)*)"
)
_SINCE = re.compile(r"\b(?:before|until|as of|previous|former)\b", re.I)
# "Where is the company that made X based?": the last word belongs to the whole question.
_ENDING = re.compile(r"\s+(?:based|headquartered|born|located|founded|hold|work|live)$", re.I)
_MORE_ORGS = re.compile(
    r"\b(?:clubs?|ports?|councils?|trusts?|stores?|networks?|bod(?:y|ies)|colleges?|schools?|shops?|museums?)$", re.I
)
_MORE_PEOPLE = re.compile(
    r"\b(?:councillors?|surveyors?|captains?|coach(?:es)?|keepers?|architects?|heads?|trainers?|teachers?|doctors?)$", re.I
)


def _kinds(noun: str) -> frozenset[str] | None:
    return ORGS if _MORE_ORGS.search(noun) else PEOPLE if _MORE_PEOPLE.search(noun) else kinds_of(noun)


@dataclass(frozen=True)
class Step:
    first: str  # the question to answer first
    start: int  # the words of the whole question that its answer stands for
    end: int
    kinds: frozenset[str] | None  # entity types the answer may have


def first_step(question: str) -> Step | None:
    if _SINCE.search(question):  # the answer to a part would be about now
        return None
    if m := _CLAUSE.search(question):
        noun, link, clause = m.groups()
        kinds = PEOPLE if link == "who" else _kinds(noun)
        if kinds is None or link in ("whose", "where"):
            return None
        end = m.end(3)
        if re.match(r"(?:where|when|in (?:which|what)|at (?:which|what)|what|which)\b", question, re.I) and (
            late := _ENDING.search(clause)
        ):
            clause, end = clause[: late.start()], m.start(3) + late.start()
        return Step(f"{'Who' if link == 'who' else f'Which {noun}'} {clause}?", m.start(), end, kinds)
    if m := _CHAIN.search(question):
        kinds = _kinds(m[2])
        ask = "Who" if kinds == PEOPLE or kinds is None else "What"
        return Step(f"{ask} is {m[1]}?", m.start(1), m.end(1), kinds or PEOPLE)
    if (m := _ROLE.search(question)) and len(re.sub(r"\W", "", question[: m.start()] + question[m.end() :])) > 12:
        before = question[: m.start()].strip().casefold()
        if before in ("who is", "who was", "who are", "what is"):
            return None
        return Step(f"Who is {m[0]}?", m.start(), m.end(), None)
    return None


def joined(question: str, steps: list[tuple[str, str | None, Answer]]) -> Answer:
    """One answer from the answers of the steps, with their citations numbered through."""
    citations: list[Citation] = []
    claims: list[Claim] = []
    lines: list[str] = []
    for n, (_, _, answer) in enumerate(steps, 1):
        number: dict[int, int] = {}
        for c in answer.citations:
            same = next((o.n for o in citations if (o.chunk_id, o.quote) == (c.chunk_id, c.quote)), None)
            if same is None:
                same = len(citations) + 1
                citations.append(c.model_copy(update={"n": same}))
            number[c.n] = same
        text = re.sub(r"\[(\d+)\]", lambda m: f"[{number.get(int(m[1]), int(m[1]))}]", answer.text)  # noqa: B023
        lines.append(f"Step {n}: {text}")
        claims += [
            c.model_copy(update={"kind": "inferred", "citations": [number[i] for i in c.citations]}) for c in answer.claims
        ]
    last = steps[-1][2]
    return Answer(
        question=question, text="\n".join(["Found in steps (combined here, not stated in one place):", *lines]), claims=claims,
        citations=citations, conflicts=[c for _, _, a in steps for c in a.conflicts], generator=last.generator,
    )  # fmt: skip


def with_evidence(result: RetrievalResult, others: list[RetrievalResult]) -> RetrievalResult:
    """The passages and facts of the steps belong to what was found for the question: every quote has to be among them."""
    chunks = {c.chunk.id: c for r in (*reversed(others), result) for c in r.chunks}
    facts = {a.id: a for r in (*others, result) for a in r.assertions}
    return result.model_copy(
        update={
            "chunks": list(chunks.values()),
            "assertions": list(facts.values()),
            "paths": [*(p for r in others for p in r.paths), *result.paths],
        }
    )
