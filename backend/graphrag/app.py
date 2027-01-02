"""Composition root: the only place that knows the concrete classes."""

from __future__ import annotations

from dataclasses import dataclass

from .config import Settings
from .db import Database
from .interfaces import LLM, Cache, Embedder, Generator, GraphStore, Parser, Retriever
from .jobs import JobRunner
from .pipeline import Extractors, Pipeline


@dataclass
class Services:
    settings: Settings
    db: Database
    cache: Cache
    embedder: Embedder
    llm: LLM | None
    parser: Parser
    extractors: Extractors
    graph: GraphStore
    retriever: Retriever
    generator: Generator
    pipeline: Pipeline
    jobs: JobRunner


def build(settings: Settings) -> Services:
    from .cache.store import SqliteCache
    from .embeddings import make_embedder
    from .extraction.entities import make_entity_extractor
    from .extraction.relations import make_relation_extractor
    from .generation import make_generator
    from .graph.store import SqliteGraphStore
    from .ingestion import make_parser
    from .llm import make_llm
    from .retrieval.engine import RetrievalEngine

    settings.data_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = Database(settings.db_path)
    cache = SqliteCache(settings.cache_path, settings.cache_max_mb, settings.cache_enabled)
    embedder = make_embedder(settings, cache)
    llm = make_llm(settings, db)
    graph = SqliteGraphStore(db, embedder, cache, llm)
    return assemble(
        settings,
        db=db,
        cache=cache,
        embedder=embedder,
        llm=llm,
        parser=make_parser(settings, cache),
        extractors=Extractors(make_entity_extractor(settings, cache, llm), make_relation_extractor(settings, cache, llm)),
        graph=graph,
        retriever=RetrievalEngine(settings, db, graph, embedder, cache),
        generator=make_generator(settings, llm, graph),
    )


def assemble(settings: Settings, **parts) -> Services:
    """Wire the modules together; tests pass stubs here."""
    pipeline = Pipeline(settings, **parts)
    return Services(
        settings=settings, pipeline=pipeline, jobs=JobRunner(pipeline.jobs, pipeline.run, pipeline.settle_graph), **parts
    )
