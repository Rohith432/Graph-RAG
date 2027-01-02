"""One message: understand it, search its standalone form again under the reader's present access, answer, and store the turn.

Earlier turns reach the rewriter and the fixed replies only. The pipeline gets one question and nothing else, so an earlier
answer cannot become evidence."""

from __future__ import annotations

import json
import re
import time
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from ..config import Settings
from ..generation.text import name_form, squash
from ..interfaces import Rewriter
from ..llm import collect_usage
from ..models import Answer, Intent, Principal, QueryResponse, RetrievalResult, Rewrite, TraceStep, Turn, TurnInfo, UserFact
from ..pipeline import Pipeline
from ..retrieval.text import content_terms
from . import replies
from .intent import UNSURE
from .rewrite import rests_on_pronoun

# Thanks and help requests between two questions do not use up the history.
_READ_BACK = 4
OFFLINE = "offline-extractive"
CONFIRMED, DECLINED = "confirmed", "declined"  # reasons of an intent that answers our own question
SURE_PASSAGES = 5  # of a full question: about the topic even when they use another name for it


_ABOUT_APP = re.compile(
    r"\b(?:app|apps|application|tool|program|you|your|yours|u|this|these|that|here|documents?|files?|uploads?|uploaded|uploading|search(?:es|ing)?|sources?"
    r"|citations?|answers?|answered|questions?|chats?|conversations?|graph|nodes?|modes?|memory|settings?|page|screen|button|dark|theme|export|password|token"
    r"|accounts?|thanks?|hello|hi|hey|bye|morning|evening|good|great|wrong|bad|nice|cool|lol|haha|wow|ok|okay|yes|no|right|correct|false|true|joke|weather"
    r"|perfect|awesome|useless|helpful|brilliant|excellent|terrible)\b",
    re.I,
)


class UnknownConversation(LookupError):
    """It does not exist, or belongs to somebody else: callers must not tell which."""


class _Steps:
    def __init__(self) -> None:
        self.trace: list[TraceStep] = []

    @contextmanager
    def step(self, stage: str) -> Iterator[dict[str, Any]]:
        detail: dict[str, Any] = {}  # ids, counts and rule names only, never text
        started = time.perf_counter()
        yield detail
        self.trace.append(TraceStep(stage=stage, ms=(time.perf_counter() - started) * 1000, detail=detail))


class ChatService:
    def __init__(self, settings: Settings, pipeline: Pipeline, rewriter: Rewriter):
        self.settings, self.pipeline, self.rewriter = settings, pipeline, rewriter
        self.conversations = pipeline.conversations

    def ask(
        self, question: str, principal: Principal, conversation_id: str | None = None, mode: str = "auto",
        top_k: int | None = None, use_cache: bool = True,
    ) -> QueryResponse:  # fmt: skip
        started = time.perf_counter()
        turns: list[Turn] = []
        proposed: Turn | None = None
        if conversation_id is not None:
            if self.conversations.get(principal, conversation_id) is None:
                raise UnknownConversation
            latest = self.conversations.turns(principal, conversation_id, limit=max(1, self.settings.history_turns * _READ_BACK))
            turns = latest if self.settings.history_turns > 0 else []
            proposed = latest[-1] if latest and self._proposed(latest[-1]) else None
        steps = _Steps()
        documents: set[str] = set()
        with collect_usage() as usage:
            typed = question
            with steps.step("intent") as d:
                # Spelling first: a typing error must not turn a command into a question, or the other way round.
                intent = self._understood(self.pipeline.understander.repair(typed, principal).text, turns, proposed)
                understanding = self.pipeline.understander.plain(typed, principal)
                if intent.gate == "question":
                    question = understanding.question
                d.update(intent.model_dump(exclude={"needs_history"}), needs_history=intent.needs_history)
            facts = self.conversations.facts(principal) if conversation_id is not None or intent.gate == "recall" else []
            if intent.gate != "question":
                rewrite = Rewrite(original=question, standalone=question)
                answer, documents = self._reply(question, intent, principal, conversation_id, turns, facts, proposed)
                response = _unsearched(answer)
            else:
                with steps.step("rewrite") as d:
                    rewrite = self._rewrite(question, intent, turns, facts, principal, conversation_id is not None)
                    d.update(
                        method=rewrite.method, changed=rewrite.changed, carried=len(rewrite.carried),
                        facts=len(rewrite.used_facts), clarify=rewrite.clarify is not None,
                    )  # fmt: skip
                if rewrite.clarify:
                    response = _unsearched(replies.reply(question, rewrite.clarify))
                else:
                    response, rewrite, intent = self._search(
                        rewrite,
                        intent,
                        principal,
                        mode,
                        top_k,
                        use_cache,
                        principal.name if conversation_id is not None else "",
                        steps,
                    )
        if understanding.question != typed and intent.gate == "question":  # kept and shown as it was typed
            method = "rules" if rewrite.method == "none" else rewrite.method
            rewrite = rewrite.model_copy(update={"original": typed, "changed": True, "method": method})
            searched = response.understanding or understanding
            response.understanding = searched.model_copy(
                update={"original": typed, "corrections": understanding.corrections, "method": "llm" if searched.method == "llm" else "rules"}
            )  # fmt: skip
        response.intent = intent
        response.usage = [*usage, *response.usage]
        if conversation_id is not None:
            response.turn = self._store(principal, conversation_id, question, rewrite, intent, response, turns, documents)
        response.trace = [*steps.trace, *response.trace]
        response.total_ms = (time.perf_counter() - started) * 1000
        return response

    # ---------- deleting: the cache and the logs hold the same words ----------
    def delete(self, principal: Principal, conversation_id: str) -> bool:
        removed = self.conversations.delete(principal, conversation_id)
        self.pipeline.forget_saved(principal.name)
        return removed

    def delete_all(self, principal: Principal) -> int:
        removed = self.conversations.delete_all(principal)
        self.pipeline.forget_saved(principal.name)
        return removed

    def delete_fact(self, principal: Principal, fact_id: str) -> bool:
        removed = self.conversations.delete_fact(principal, fact_id)
        self.pipeline.forget_saved(principal.name)
        return removed

    # ---------- understanding ----------
    def _understood(self, question: str, turns: list[Turn], proposed: Turn | None) -> Intent:
        if proposed:
            if replies.agrees(question, proposed.intent.gate):
                return Intent(gate=proposed.intent.gate, score=1, margin=1, source="rule", reason=CONFIRMED)
            if replies.NO.fullmatch(question):
                return Intent(gate="small_talk", score=1, margin=1, source="rule", reason=DECLINED)
        intent = self.pipeline.classify(question, has_history=any(t.intent.gate == "question" for t in turns))
        if intent.gate in ("app_help", "small_talk", "feedback") and intent.source == "model" and not _ABOUT_APP.search(question):
            # "My kid is ill, who do I phone?" sounds like a request for help with the app. Nothing in it is about the app.
            intent = intent.model_copy(update={"gate": "question", "reason": "not about the app"})
        asked_back = turns and turns[-1].rewrite is not None and turns[-1].rewrite.clarify is not None
        if asked_back and (intent.gate == "question" or intent.source != "rule"):  # "Jonas" answers our question
            return intent.model_copy(update={"gate": "question", "needs_history": True})
        return intent

    def _rewrite(
        self, question: str, intent: Intent, turns: list[Turn], facts: list[UserFact], principal: Principal, in_conversation: bool
    ) -> Rewrite:
        searchable = bool(content_terms(question))
        if not in_conversation and (searchable or not intent.needs_history):
            return Rewrite(original=question, standalone=question)
        asked = [t for t in turns if t.intent.gate == "question"][-self.settings.history_turns :]
        rewrite = self.rewriter.rewrite(question, intent, asked, facts, principal)
        # "Who leads the company?" has words of its own to search for; "How much did they pay for it?" is about nothing yet.
        if rewrite.clarify and searchable and not asked and not rewrite.options and not rests_on_pronoun(question):
            return rewrite.model_copy(update={"clarify": None})
        return rewrite

    def _search(
        self, rewrite: Rewrite, intent: Intent, principal: Principal, mode: str, top_k: int | None, use_cache: bool, owner: str, steps: _Steps
    ) -> tuple[QueryResponse, Rewrite, Intent]:  # fmt: skip
        """A rewrite must not make a question harder to answer than the message was."""
        # What a user told the app shaped this answer, so it must not outlive the fact in a shared cache.
        use_cache = use_cache and not rewrite.used_facts
        routed = self._routed(intent, rewrite, mode)
        response = self.pipeline.query(rewrite.standalone, principal, mode, top_k, use_cache, intent=routed, owner=owner)
        if not rewrite.changed or response.answer.generator != OFFLINE:
            return response, rewrite, routed
        with steps.step("own_words") as d:
            d["used"] = self._in_own_words(response, rewrite, routed if mode == "auto" else None, principal)
        if response.answer.abstained and not intent.needs_history and not rewrite.used_facts:
            # It was only perhaps about the last topic.
            typed = rewrite.original
            plain = self.pipeline.query(typed, principal, mode, top_k, use_cache, intent=intent, owner=owner)
            if not plain.answer.abstained:
                return plain, Rewrite(original=typed, standalone=typed), intent
        return response, rewrite, routed

    def _in_own_words(self, response: QueryResponse, rewrite: Rewrite, intent: Intent | None, principal: Principal) -> bool:
        """The offline generator wants every part of a question in one sentence, and a full question has more parts than the message.
        So when it finds nothing, it reads the passages found for the full question once more with the message alone. They still have
        to be about the topic: the best ones, and of the others those with a name that was carried over. An earlier question that was
        added as context is never answered again."""
        quoted = rewrite.standalone.endswith("?)") and not rewrite.original.endswith("?)")
        if not (response.answer.abstained or quoted):
            return False
        found = response.retrieval
        names = [squash(n) for n in rewrite.carried]
        chunks = [
            c for n, c in enumerate(found.chunks)
            if n < SURE_PASSAGES or not names or any(name in squash(f"{c.document_title} {c.chunk.text}") for name in names)
        ]  # fmt: skip
        asked = squash(rewrite.original)
        linked = [e for e in found.entities if squash(e.matched_text) in asked]
        own = found.model_copy(
            update={
                "question": rewrite.original,
                "chunks": chunks,
                "entities": linked,
                "assertions": [],
                "paths": [],
                "communities": [],
            }
        )
        topic = frozenset(e.entity.id for e in found.entities if e.method != "embedding" and squash(e.matched_text) in names)
        answer = self.pipeline.generator.answer(own, principal, intent, topic=topic)
        if answer.abstained and not quoted or self._about_another(answer, names, principal):
            return False
        response.answer = answer
        return True

    def _routed(self, intent: Intent, rewrite: Rewrite, mode: str) -> Intent:
        """The route of the question that is searched: "and Kelp?" says nothing about it, its standalone form does."""
        if not rewrite.changed or mode != "auto":
            return intent
        again = self.pipeline.classify(rewrite.standalone)
        if again.gate != "question" or again.source == "default":
            return intent
        return again.model_copy(update={"needs_history": intent.needs_history})

    # ---------- messages that need no search ----------
    def _about_another(self, answer: Answer, names: list[str], principal: Principal) -> bool:
        """Is something cited that names another thing of the same kind, and not the one the question is about?"""
        if not names:
            return False
        entities = self.pipeline.graph.entities(principal.groups).values()
        known = {e.id: [name_form(n) for n in (e.name, *e.aliases)] for e in entities}
        topic = [e for e in entities if set(known[e.id]) & set(names)]
        own = {n for e in topic for n in known[e.id]} | set(names)
        kinds = {e.type for e in topic}
        others = [n for e in entities if e.type in kinds for n in known[e.id] if not any(n in o or o in n for o in own)]
        for quote in (squash(c.quote) for c in answer.citations):
            if not any(n in quote for n in own) and any(n in quote for n in others):
                return True
        return False

    @staticmethod
    def _proposed(turn: Turn) -> bool:
        """Did the app ask, in this very turn, whether to store or delete something?"""
        return turn.intent.reason == UNSURE and turn.answer is not None and turn.answer.text.startswith("Should I ")

    def _reply(
        self,
        question: str,
        intent: Intent,
        principal: Principal,
        conversation_id: str | None,
        turns: list[Turn],
        facts: list[UserFact],
        proposed: Turn | None,
    ) -> tuple[Answer, set[str]]:
        """The reply, and the documents whose titles it names."""
        gate, documents = intent.gate, set()
        if intent.reason == DECLINED:
            text = replies.NOTHING_CHANGED
        elif gate == "small_talk":
            text = replies.small_talk(question, self._facts(principal))
        elif gate == "app_help":
            text = replies.app_help(question, self._facts(principal))
        elif gate == "recall":
            text = replies.recalled(facts, turns)
        elif gate == "feedback":
            last = next((t for t in reversed(turns) if t.intent.gate == "question"), None)
            documents = {c.document_id for c in last.answer.citations} if last and last.answer else set()
            text = replies.feedback(question, last)
        elif conversation_id is None:
            text = replies.ONLY_IN_CONVERSATION
        elif intent.reason == UNSURE:
            text = replies.shall_i_remember(question) if gate == "remember" else replies.shall_i_forget(question, facts)
        elif gate == "remember":
            text = self._remember(proposed.question if proposed and intent.reason == CONFIRMED else question, principal)
        else:
            if proposed and proposed.answer and intent.reason == CONFIRMED:
                chosen = replies.confirmed(proposed.question, proposed.answer.text, facts)
            else:
                chosen = replies.forget(question, facts)
            for fact in chosen.delete:
                self.delete_fact(principal, fact.id)
            text = chosen.text
        return replies.reply(question, text), documents

    def _remember(self, question: str, principal: Principal) -> str:
        fact = replies.fact_in(question)
        if not fact:
            return replies.NOTHING_TO_REMEMBER
        try:
            return replies.remembered(self.conversations.add_fact(principal, fact))
        except ValueError as exc:  # too long or too many; the message is written to be shown
            return f"I did not save that. {exc}"

    def _facts(self, principal: Principal) -> replies.AppFacts:
        with self.pipeline.db.connect() as con:
            documents, passages = con.execute(
                "SELECT COUNT(DISTINCT d.id), COUNT(c.id) FROM documents d LEFT JOIN chunks c ON c.document_id=d.id"
                " WHERE d.access_group IN (SELECT value FROM json_each(?))",
                (_json(principal.groups),),
            ).fetchone()
        return replies.AppFacts(
            documents=documents, passages=passages, provider=self.settings.provider,
            conversation_days=self.settings.conversation_days, max_upload_mb=self.settings.max_upload_mb,
        )  # fmt: skip

    # ---------- storing ----------
    def _store(
        self, principal: Principal, conversation_id: str, question: str, rewrite: Rewrite, intent: Intent,
        response: QueryResponse, turns: list[Turn], documents: set[str],
    ) -> TurnInfo:  # fmt: skip
        previous = turns[-1].focus if turns else []
        searched = bool(response.trace)
        try:
            turn = self.conversations.add_turn(
                principal, conversation_id, question=question, rewrite=rewrite, intent=intent, answer=response.answer,
                document_ids=sorted(documents | self._rests_on(response, rewrite, principal)),
                focus=self.rewriter.focus(response.retrieval, response.answer, previous) if searched else previous,
            )  # fmt: skip
        except LookupError:  # deleted while the question was being answered
            self.pipeline.forget_saved(principal.name)
            raise UnknownConversation from None
        self._recheck(response.answer)
        return TurnInfo(
            conversation_id=conversation_id, turn_id=turn.id, ordinal=turn.ordinal, intent=intent, rewrite=rewrite
        )  # fmt: skip

    def _rests_on(self, response: QueryResponse, rewrite: Rewrite, principal: Principal) -> set[str]:
        """Documents behind the stored text: those it cites, and those that gave it a name which no quote shows and the user did
        not write (a theme title, a "similar names" hint, a name carried over from an earlier turn)."""
        answer, result = response.answer, response.retrieval
        quotes = [(c.document_id, c.quote) for c in answer.citations]
        quotes += [(e.document_id, e.quote) for c in answer.conflicts for a in c.assertions for e in a.evidence]
        documents = {d for d, _ in quotes}
        if answer.generator == replies.GENERATOR and not rewrite.clarify:
            return documents
        if answer.generator not in (replies.GENERATOR, OFFLINE):  # a model can repeat what it saw without citing it
            shown = [*result.assertions, *(a for path in result.paths for a in path.assertions)]
            documents |= {c.chunk.document_id for c in result.chunks} | {e.document_id for a in shown for e in a.evidence}
            summarised = [e for c in result.communities for e in c.evidence_ids]
            with self.pipeline.db.connect() as con:
                sql = "SELECT DISTINCT document_id FROM evidence WHERE id IN (SELECT value FROM json_each(?))"
                documents |= {row[0] for row in con.execute(sql, (_json(summarised),))}
        known = squash(" \n ".join([rewrite.original, *(q for _, q in quotes)]))
        text = squash(" \n ".join([answer.text, answer.abstain_reason or "", rewrite.standalone, *rewrite.options]))
        entities = self.pipeline.graph.entities(principal.groups).values()
        names = {e.id for e in entities if (form := squash(e.name)).strip() and form in text and form not in known}
        with self.pipeline.db.connect() as con:
            for entity_id in names:
                rows = con.execute(
                    "SELECT DISTINCT m.document_id FROM mentions m JOIN documents d ON d.id=m.document_id"
                    " WHERE m.entity_id=? AND d.access_group IN (SELECT value FROM json_each(?))",
                    (entity_id, _json(principal.groups)),
                )
                sources = {row[0] for row in rows}
                if not sources & documents:
                    documents |= sources
        return documents

    def _recheck(self, answer: Answer) -> None:
        """An edit during the question removed passages that this turn shows, and could not withhold it: it was not stored yet.
        (The store itself checks for deleted documents.)"""
        cited = {(c.document_id, c.chunk_id) for c in answer.citations}
        cited |= {(e.document_id, e.chunk_id) for c in answer.conflicts for a in c.assertions for e in a.evidence}
        with self.pipeline.db.connect() as con:
            stale = {d for d, c in cited if not con.execute("SELECT 1 FROM chunks WHERE id=?", (c,)).fetchone()}
        if stale:
            with self.pipeline.db.write() as con:
                con.execute("PRAGMA secure_delete=ON")
                for document_id in stale:
                    self.conversations.forget_document(con, document_id)


def _unsearched(answer: Answer) -> QueryResponse:
    return QueryResponse(answer=answer, retrieval=RetrievalResult(question=answer.question, mode="none"), trace=[])


def _json(values: Any) -> str:
    return json.dumps(sorted(values))
