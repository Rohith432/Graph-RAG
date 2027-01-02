"""Module boundaries. Implementations live in the named packages; callers depend only on these."""

from __future__ import annotations

import sqlite3
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any, Literal, Protocol

import numpy as np

from .models import (
    Answer,
    Assertion,
    Chunk,
    Community,
    Conflict,
    Conversation,
    Entity,
    EntityExtraction,
    Intent,
    LLMResult,
    ParsedDocument,
    Principal,
    RelationExtraction,
    RetrievalResult,
    Rewrite,
    Turn,
    UserFact,
)  # fmt: skip

Tier = Literal["small", "medium", "large"]


class Cache(Protocol):  # graphrag.cache.store.SqliteCache(path, max_mb, enabled)
    def get_or_compute(
        self,
        stage: str,
        key: dict[str, Any],
        compute: Callable[[], Any],
        *,
        scope: str = "",
        deps: Iterable[str] = (),
        ttl: float | None = None,
    ) -> tuple[Any, bool]:
        """Return (JSON value, hit). Key = sha256(canonical JSON of stage, stage version, scope, key)."""
        ...

    def get(self, stage: str, key: dict[str, Any], *, scope: str = "") -> Any | None: ...
    def put(
        self, stage: str, key: dict[str, Any], value: Any, *, scope: str = "", deps: Iterable[str] = (), ttl: float | None = None
    ) -> None: ...
    def invalidate(self, dep: str) -> int: ...  # drop every entry that declared this dependency, e.g. "doc:<id>"
    def clear(self, stage: str | None = None) -> int: ...
    def cleanup(self) -> dict[str, int]: ...  # expired + over-size (LRU) entries
    def stats(self) -> dict[str, Any]: ...  # per stage: entries, bytes, hits, misses, hit_rate, saved_ms, avoided_llm_calls
    def entries(self, stage: str | None = None, limit: int = 100) -> list[dict[str, Any]]: ...  # metadata only, never values


class Embedder(Protocol):  # graphrag.embeddings.make_embedder(settings, cache)
    name: str  # model id + version, part of cache keys
    dim: int
    semantic: bool  # False for the hashing fallback

    def embed(self, texts: Sequence[str]) -> np.ndarray: ...  # (n, dim) float32, L2-normalised; cached per text


class LLM(Protocol):  # graphrag.llm.make_llm(settings, db) -> LLM | None (None when offline)
    provider: str

    def model_for(self, tier: Tier) -> str: ...
    def complete_json(
        self, *, task: str, system: str, user: str, schema: dict[str, Any], tier: Tier, max_output_tokens: int = 2000
    ) -> LLMResult:
        """No tools. Validates against schema, retries once with the error, records usage in usage_ledger."""
        ...


class Parser(Protocol):  # graphrag.ingestion.make_parser(settings, cache)
    def validate(self, path: Path, filename: str) -> str: ...  # media type, or raises IngestError
    def parse(self, path: Path, filename: str) -> tuple[ParsedDocument, bool]: ...  # (doc, cache hit)
    def chunk(self, document_id: str, parsed: ParsedDocument) -> list[Chunk]: ...


class EntityExtractor(Protocol):  # graphrag.extraction.entities.make_entity_extractor(settings, cache, llm)
    fingerprint: str  # extractor + model + prompt hash + ontology version

    def extract(self, chunk_text: str, *, title: str | None = None) -> tuple[EntityExtraction, bool]:
        """`title` is context for resolving "we" and bare headings; names and quotes still come from the chunk only."""
        ...


class RelationExtractor(Protocol):  # graphrag.extraction.relations.make_relation_extractor(settings, cache, llm)
    fingerprint: str

    def extract(
        self, chunk_text: str, entities: EntityExtraction, *, title: str | None = None
    ) -> tuple[RelationExtraction, bool]: ...


class GraphStore(Protocol):  # graphrag.graph.store.SqliteGraphStore(db, embedder, cache, llm=None)
    """Every read takes groups and returns only what documents in those access groups support."""

    def rebuild(self, con: sqlite3.Connection, touched_documents: set[str] | None = None) -> dict[str, Any]:
        """Re-derive entities/mentions/assertions/evidence/conflict status from raw_extractions inside the caller's
        transaction, writing only changed rows. Result must equal a full rebuild. Returns counts and timings."""
        ...

    def search_entities(self, q: str, groups: frozenset[str], type: str | None = None, limit: int = 50) -> list[Entity]: ...
    def entity(self, entity_id: str, groups: frozenset[str]) -> Entity | None: ...
    def entities(self, groups: frozenset[str]) -> dict[str, Entity]: ...  # cached per (index_version, groups)
    def mentions(self, entity_id: str, groups: frozenset[str], limit: int = 50) -> list[dict[str, Any]]: ...
    def assertions(
        self,
        groups: frozenset[str],
        *,
        entity_ids: set[str] | None = None,
        ids: set[str] | None = None,
        relations: set[str] | None = None,
        with_evidence: bool = True,
    ) -> list[Assertion]: ...
    def possible_same_as(self, entity_id: str, groups: frozenset[str]) -> list[dict[str, Any]]: ...  # shape of GET /entities/{id}
    def conflicts(self, groups: frozenset[str], entity_ids: set[str] | None = None) -> list[Conflict]: ...
    def projection(self, groups: frozenset[str]) -> Projection: ...  # cached per (index_version, groups)
    def communities(
        self, groups: frozenset[str], level: int | None = None
    ) -> list[Community]: ...  # lazily (re)built for the scope
    def neighborhood(self, entity_id: str, groups: frozenset[str], depth: int = 1, limit: int = 150) -> dict[str, Any]: ...
    def validate(self) -> list[str]: ...  # integrity problems; [] when sound


class Projection(Protocol):  # graphrag.graph.projection.Projection
    """Read-only in-memory graph for one scope. Nodes: entity ids and chunk ids. Mention edges are NOT relationships."""

    entity_ids: list[str]
    chunk_ids: list[str]

    def neighbors(
        self, entity_id: str
    ) -> list[tuple[str, str]]: ...  # (other entity id, assertion id), positive assertions, both directions
    def entity_chunks(self, entity_id: str) -> list[str]: ...
    def degree(self, entity_id: str) -> int: ...
    def ppr(
        self, entity_reset: dict[str, float], chunk_reset: dict[str, float], damping: float, include_relations: bool = True
    ) -> tuple[dict[str, float], dict[str, float]]: ...  # (entity scores, chunk scores)


class Retriever(Protocol):  # graphrag.retrieval.engine.RetrievalEngine(settings, db, graph, embedder, cache)
    def retrieve(
        self, question: str, principal: Principal, mode: str = "auto", top_k: int | None = None, use_cache: bool = True
    ) -> RetrievalResult: ...


class Generator(Protocol):  # graphrag.generation.make_generator(settings, llm, graph)
    name: str

    def answer(self, result: RetrievalResult, principal: Principal) -> Answer: ...


class IntentClassifier(Protocol):  # graphrag.conversation.intent.make_intent_classifier(settings, llm)
    fingerprint: str

    def classify(self, message: str, *, has_history: bool = False) -> Intent: ...  # never raises; falls back to lookup


class Rewriter(Protocol):  # graphrag.conversation.rewrite.make_rewriter(settings, llm, graph, retriever)
    def rewrite(
        self, message: str, intent: Intent, turns: list[Turn], facts: list[UserFact], principal: Principal
    ) -> Rewrite: ...
    def focus(self, result: RetrievalResult, answer: Answer, previous: list[str]) -> list[str]: ...  # entity ids, newest first


class ConversationStore(Protocol):  # graphrag.conversation.store.SqliteConversationStore(db, settings)
    """Every call is limited to principal.name. Answers are re-checked against the reader's groups on every read."""

    def create(self, principal: Principal, title: str = "") -> Conversation: ...
    def list(self, principal: Principal) -> list[Conversation]: ...
    def get(self, principal: Principal, conversation_id: str) -> Conversation | None: ...
    def rename(self, principal: Principal, conversation_id: str, title: str) -> Conversation | None: ...
    def turns(self, principal: Principal, conversation_id: str, limit: int | None = None) -> list[Turn]: ...  # oldest first
    def add_turn(
        self,
        principal: Principal,
        conversation_id: str,
        *,
        question: str,
        rewrite: Rewrite,
        intent: Intent,
        answer: Answer,
        document_ids: list[str],
        focus: list[str],
    ) -> Turn: ...
    def delete(self, principal: Principal, conversation_id: str) -> bool: ...
    def delete_all(self, principal: Principal) -> int: ...  # conversations and facts
    def facts(self, principal: Principal) -> list[UserFact]: ...
    def add_fact(self, principal: Principal, text: str) -> UserFact: ...
    def delete_fact(self, principal: Principal, fact_id: str) -> bool: ...
    def export(self, principal: Principal) -> dict[str, Any]: ...
    def forget_document(self, con: sqlite3.Connection, document_id: str) -> None: ...  # inside the delete transaction
    def expire(self) -> int: ...  # retention


class IngestError(ValueError):
    """Safe to show to the user: carries no paths, secrets or document text."""
