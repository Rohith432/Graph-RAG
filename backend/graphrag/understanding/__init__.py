"""Understands a question before anything is searched: repair, unwrap, rephrase, and other wordings to search as well.

The rules need no key. With a provider, one small call may rephrase better; what it returns is checked here, and the rules stand when
it fails or changes what is asked. The reader's own question always keeps the most weight: a rephrasing that drifts must not decide."""

from __future__ import annotations

import logging
import re
import secrets

from ..config import Settings
from ..db import Database
from ..interfaces import LLM, Cache
from ..models import Principal, Understanding
from ..prompts import load
from ..retrieval.text import STOPWORDS, content_terms, normalise
from .phrasing import full_question, reworded, unwrapped
from .spelling import Repair, Speller, english

log = logging.getLogger(__name__)
MAX_ALTERNATIVES = 4
_NAME = re.compile(r"(?<![.?!]\s)(?<!^)\b[A-Z][\w&.-]*")
_NUMBER = re.compile(r"\d[\d.,:/-]*")
_NOT = re.compile(r"\b(?:not|no|never|without|except|neither|nor)\b|n['’]t\b", re.I)


class Understander:
    def __init__(self, settings: Settings, db: Database, cache: Cache, llm: LLM | None):
        self._settings, self._cache, self._llm = settings, cache, llm
        self.speller = Speller(db)
        self._prompt = load("understand") if llm else None

    def repair(self, text: str, principal: Principal) -> Repair:
        """Spelling only: enough to tell a question from a command."""
        return self.speller.repair(normalise(text), principal.groups) if self._settings.understand else Repair(text)

    def plain(self, text: str, principal: Principal) -> Understanding:
        """Without a model, and without other wordings. Applying it twice changes nothing."""
        repair = self.repair(text, principal)
        question = full_question(unwrapped(repair.text)) if self._settings.understand else text
        changed = question != normalise(text)
        return Understanding(
            original=text, question=question if changed else text, corrections=list(repair.changes), method="rules" if changed else "none"
        )  # fmt: skip

    def understand(self, text: str, principal: Principal, use_cache: bool = True, owner: str = "") -> Understanding:
        plain = self.plain(text, principal)
        if not self._settings.understand:
            return plain
        alternatives = reworded(plain.question, self.speller.vocabulary(principal.groups).counts)
        if self._llm is None:
            return plain.model_copy(update={"alternatives": alternatives})
        answer = self._ask_model(plain.question, use_cache, owner)
        if answer is None:
            return plain.model_copy(update={"alternatives": alternatives})
        question = answer["question"] if faithful(plain.question, answer["question"]) else plain.question
        # Another wording may leave names and numbers out, but must not bring in new ones: that would be knowledge of the model.
        others = [a for a in (*answer["alternatives"], *answer["parts"]) if not invented(plain.question, a)]
        if question != plain.question:
            others.insert(0, plain.question)
        kept = list(dict.fromkeys(a.strip() for a in [*others, *alternatives] if a.strip() and a.strip() != question))
        return plain.model_copy(update={"question": question, "alternatives": kept[:MAX_ALTERNATIVES], "method": "llm"})

    def _ask_model(self, question: str, use_cache: bool, owner: str) -> dict | None:
        assert self._llm and self._prompt
        key = {"question": question, "prompt": self._prompt.id, "model": self._llm.model_for("small"), "owner": owner}
        if use_cache and (stored := self._cache.get("understand", key)):
            return stored
        marker = f"=== MESSAGE {secrets.token_hex(12)} ==="
        try:
            data = self._llm.complete_json(
                task="understand", system=self._prompt.system, user=f"{marker}\n{question}\n{marker}", schema=self._prompt.schema,
                tier="small", max_output_tokens=500,
            ).data  # fmt: skip
        except Exception as error:  # noqa: BLE001 (any failure: the rules' reading is good enough to search with)
            log.warning("understanding by model failed: %s", type(error).__name__)
            return None
        if use_cache:
            deps = [f"user:{owner}"] if owner else []  # the question of a conversation goes when the conversation goes
            self._cache.put("understand", key, data, ttl=self._settings.answer_ttl_s, deps=deps)
        return data


def _marks(text: str) -> tuple[set[str], set[str]]:
    return {n.rstrip(".,:/-") for n in _NUMBER.findall(text)}, {n.casefold().rstrip(".") for n in _NAME.findall(text)}


def invented(question: str, other: str) -> bool:
    """Does the other wording have a number or a name that the question does not?"""
    low = question.casefold()
    numbers, names = _marks(other)
    first = other.split()[0].strip("\"'“”.,:?") if other.split() else ""
    if first[:1].isupper() and first.casefold() not in english() and first.casefold().split("'")[0] not in STOPWORDS:
        names.add(first.casefold())  # a capital at the start says nothing, unless the word is no ordinary word
    return bool(numbers - _marks(question)[0]) or any(n not in low for n in names)


def faithful(question: str, other: str) -> bool:
    """The same numbers, names and negation, something to search for, and not an essay."""
    if not content_terms(other) or len(other) > 2 * len(question) + 60 or invented(question, other):
        return False
    numbers, names = _marks(question)
    low = other.casefold()
    return (
        numbers <= _marks(other)[0] and all(n in low for n in names) and bool(_NOT.search(question)) == bool(_NOT.search(other))
    )
