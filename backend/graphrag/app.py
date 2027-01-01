"""Composition root: the only place that knows the concrete classes."""

from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from typing import BinaryIO

from .config import Settings
from .db import Database
from .interfaces import LLM, Cache, Embedder, Generator, GraphStore, IngestError, Parser, Retriever
from .jobs import Job, JobRunner, JobStore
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

    def receive(self, source: BinaryIO, filename: str, principal: str, access_group: str) -> Job:
        """Store one incoming file under a generated name and check it. The returned job has not been queued."""
        name = clean_filename(filename)
        job = self.jobs.store.create("ingest", principal, access_group, filename=name, status="running", stage="validate")
        path = self.pipeline.files / job.id
        limit = self.settings.max_upload_mb * 1024 * 1024
        try:
            size = 0
            with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as target:
                while block := source.read(1024 * 1024):
                    size += len(block)
                    if size > limit:
                        raise IngestError(f"The file is larger than {self.settings.max_upload_mb} MB")
                    target.write(block)
            self.parser.validate(path, name)
        except BaseException as exc:
            path.unlink(missing_ok=True)
            message = str(exc) if isinstance(exc, IngestError) else "The file could not be stored"
            self.jobs.store.update(job.id, status="failed", error=message, stage=None)
            if not isinstance(exc, IngestError):
                raise
        return self.jobs.store.get(job.id) or job


def clean_filename(filename: str) -> str:
    """Display name only; it is never used as a path."""
    name = unicodedata.normalize("NFC", re.split(r"[/\\]", filename)[-1])
    name = "".join(c for c in name if unicodedata.category(c)[0] != "C").strip()
    if len(name) > 200:
        stem, dot, suffix = name.rpartition(".")
        name = f"{stem[: 199 - len(suffix)]}{dot}{suffix}" if dot and len(suffix) < 20 else name[:200]
    return name or "unnamed"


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
    return Services(settings=settings, pipeline=pipeline, jobs=JobRunner(JobStore(parts["db"]), pipeline.run), **parts)
