"""The only evaluation module that touches the application. Everything else works on the plain data returned here."""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).parents[1] / "backend"))
from graphrag.config import Settings  # noqa: E402
from graphrag.models import Answer, Assertion, Intent, Principal, RetrievalResult, Rewrite  # noqa: E402

TOP_K = 10


def _build(settings: Settings) -> Any:
    from graphrag.app import build  # imported late so that the stub tests do not need the whole application

    return build(settings)


@dataclass
class Reply:
    retrieval: RetrievalResult
    answer: Answer | None
    ms: float
    answer_cache_hit: bool = False
    intent: Intent | None = None
    rewrite: Rewrite | None = None  # only for a message that belongs to a conversation


@dataclass
class System:
    """One application instance over one data directory."""

    data_dir: Path
    overrides: dict[str, Any] = field(default_factory=dict)
    documents: dict[str, str] = field(default_factory=dict)  # application document id -> gold document id
    build: Callable[[Settings], Any] = _build

    def __post_init__(self) -> None:
        self.settings = Settings(_env_file=None, **{"provider": "offline", **self.overrides, "data_dir": self.data_dir})
        self.app = self.build(self.settings)

    def with_settings(self, **overrides: Any) -> System:
        """Same indexed data, other query-time settings."""
        return System(self.data_dir, {**self.overrides, **overrides}, self.documents, self.build)

    def ingest(self, paths: dict[str, Path], groups: dict[str, str]) -> float:
        """Ingest files one after another; return seconds. A document that fails stops the run."""
        start = time.perf_counter()
        for gold_id, path in paths.items():
            job = self.app.pipeline.ingest_path(path, access_group=groups.get(gold_id, "default"), more_to_come=True)
            if job.status not in ("done", "skipped") or not job.document_id:
                raise RuntimeError(f"ingestion of {gold_id} ended as {job.status}: {job.error}")
            self.documents[job.document_id] = gold_id
        self.app.pipeline.settle_graph()
        return time.perf_counter() - start

    # ---------- queries ----------
    @staticmethod
    def principal(groups: list[str], user: str = "evaluation") -> Principal:
        return Principal(name=user, groups=frozenset(groups))

    def retrieve(self, question: str, groups: list[str], mode: str, use_cache: bool = False) -> Reply:
        start = time.perf_counter()
        result = self.app.retriever.retrieve(question, self.principal(groups), mode=mode, top_k=TOP_K, use_cache=use_cache)
        return Reply(result, None, (time.perf_counter() - start) * 1000)

    def ask(self, question: str, groups: list[str], mode: str, use_cache: bool = False) -> Reply:
        """Full answer, through pipeline.query when the application has it (that is where answers are cached)."""
        query = getattr(self.app.pipeline, "query", None)
        start = time.perf_counter()
        if query is None:
            reply = self.retrieve(question, groups, mode, use_cache)
            reply.answer = self.generate(reply.retrieval, groups)
        else:
            response = query(question, self.principal(groups), mode=mode, top_k=TOP_K, use_cache=use_cache)
            reply = Reply(response.retrieval, response.answer, 0.0, response.answer_cache_hit)
        reply.ms = (time.perf_counter() - start) * 1000
        return reply

    def generate(self, result: RetrievalResult, groups: list[str]) -> Answer:
        return self.app.generator.answer(result, self.principal(groups))

    # ---------- conversations ----------
    def classify(self, message: str, has_history: bool) -> tuple[Intent, float]:
        start = time.perf_counter()
        intent = self.app.intents.classify(message, has_history=has_history)
        return intent, (time.perf_counter() - start) * 1000

    def start_conversation(self, user: str, groups: list[str]) -> str:
        return self.app.conversations.create(self.principal(groups, user)).id

    def chat(self, message: str, groups: list[str], user: str, conversation_id: str | None, use_cache: bool = False) -> Reply:
        """One message through ChatService. A clarifying question is not an answer, so it is marked as an abstention."""
        start = time.perf_counter()
        response = self.app.chat.ask(
            message, self.principal(groups, user), conversation_id, mode="auto", top_k=TOP_K, use_cache=use_cache
        )
        ms, rewrite = (time.perf_counter() - start) * 1000, response.turn.rewrite if response.turn else None
        answer = response.answer.model_copy(update={"abstained": True}) if rewrite and rewrite.clarify else response.answer
        return Reply(response.retrieval, answer, ms, response.answer_cache_hit, response.intent, rewrite)

    def visible_to(self, user: str, groups: list[str], conversation_id: str) -> dict[str, int]:
        """How much of one conversation, and of all stored facts, another user can read."""
        store, reader = self.app.conversations, self.principal(groups, user)
        try:
            turns = len(store.turns(reader, conversation_id))
        except (LookupError, PermissionError, ValueError):
            turns = 0
        return {
            "listed": sum(c.id == conversation_id for c in store.list(reader)),
            "opened": int(store.get(reader, conversation_id) is not None), "turns": turns, "facts": len(store.facts(reader)),
        }  # fmt: skip

    def turn_count(self, user: str, groups: list[str], conversation_id: str) -> int:
        return len(self.app.conversations.turns(self.principal(groups, user), conversation_id))

    # ---------- what was indexed ----------
    def _rows(self, sql: str) -> list[dict[str, Any]]:
        with self.app.db.connect() as con:
            return [dict(row) for row in con.execute(sql)]

    def chunks(self) -> dict[str, tuple[str, str]]:
        """chunk id -> (gold document id, text)"""
        return {
            r["id"]: (self.documents[r["document_id"]], r["text"]) for r in self._rows("SELECT id, document_id, text FROM chunks")
        }

    def mentions(self) -> list[dict[str, Any]]:
        """id, document (gold id), entity, surface, type, name, aliases"""
        rows = self._rows(
            "SELECT m.id, m.document_id, m.entity_id, m.surface, e.type, e.name, e.aliases_json FROM mentions m "
            "JOIN entities e ON e.id = m.entity_id ORDER BY m.document_id, m.chunk_id, m.start"
        )
        return [
            {"id": r["id"], "document": self.documents[r["document_id"]], "entity": r["entity_id"], "surface": r["surface"],
             "type": r["type"], "name": r["name"], "aliases": json.loads(r["aliases_json"])}
            for r in rows
        ]  # fmt: skip

    def assertions(self, groups: list[str]) -> list[Assertion]:
        return self.app.graph.assertions(frozenset(groups), with_evidence=True)

    def graph_state(self, groups: list[str]) -> dict[str, Any]:
        scope = frozenset(groups)
        return {
            "integrity_problems": len(self.app.graph.validate()),
            "conflicts": len(self.app.graph.conflicts(scope)),
            "communities": len(self.app.graph.communities(scope)),
        }

    def describe(self) -> dict[str, Any]:
        """Settings without secrets, plus the parts actually in use."""
        shown = {
            key: str(value) if isinstance(value, Path) else value
            for key, value in self.settings.model_dump().items() if not key.endswith("_api_key") and key != "data_dir"
        }  # fmt: skip
        return {"settings": shown, "embedder": self.app.embedder.name, "generator": self.app.generator.name}
