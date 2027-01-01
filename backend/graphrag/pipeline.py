"""Ingestion, deletion and question answering: the only module that sees all the others."""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import time
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from typing import Any, NamedTuple, TypeVar
from uuid import uuid4

from . import ontology
from .config import Settings
from .db import Database, bump_index_version, now
from .interfaces import (
    LLM, Cache, Embedder, EntityExtractor, Generator, GraphStore, IngestError, Parser, RelationExtractor, Retriever,
)  # fmt: skip
from .jobs import Interrupted, Job, Progress, Status
from .models import Chunk, ParsedDocument, Principal, QueryResponse, TraceStep, Usage
from .security.audit import describe

log = logging.getLogger(__name__)
T = TypeVar("T")

_EMBED_BATCH = 64
_LLM_WORKERS = 4
# Share of the progress bar at which each stage starts.
_STARTS = {"validate": 0.0, "parse": 0.02, "chunk": 0.15, "entities": 0.17, "relations": 0.45, "embed": 0.75, "store": 0.9}
_ENDS = dict(zip(_STARTS, [*list(_STARTS.values())[1:], 1.0], strict=True))
_RETRIEVAL_SETTINGS = (
    "rrf_k", "ppr_damping", "ppr_passage_weight", "max_seeds", "max_hops", "context_tokens", "abstain_dense", "abstain_coverage",
)  # fmt: skip


class Extractors(NamedTuple):
    entities: EntityExtractor
    relations: RelationExtractor


class _Run:
    """Timings, cache hits and counts of one job."""

    def __init__(self, progress: Progress):
        self.progress = progress
        self.timings: dict[str, float] = {}
        self.hits: dict[str, int] = {}
        self.counts: dict[str, Any] = {}

    @contextmanager
    def stage(self, name: str, report: bool = True) -> Iterator[None]:
        if report:
            self.progress(name, _STARTS[name])
        started = time.perf_counter()
        yield
        self.timings[name] = round((time.perf_counter() - started) * 1000, 1)

    def advance(self, stage: str, done: int, total: int) -> None:
        self.progress(stage, _STARTS[stage] + (_ENDS[stage] - _STARTS[stage]) * done / max(total, 1))

    def detail(self) -> dict[str, Any]:
        return {"timings_ms": self.timings, "cache_hits": self.hits, "counts": self.counts}


def sha256_file(path: Path) -> str:
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


class Pipeline:
    def __init__(
        self, settings: Settings, db: Database, cache: Cache, embedder: Embedder, llm: LLM | None, parser: Parser,
        extractors: Extractors, graph: GraphStore, retriever: Retriever, generator: Generator,
    ):  # fmt: skip
        self.settings = settings
        self.db = db
        self.cache = cache
        self.embedder = embedder
        self.llm = llm
        self.parser = parser
        self.extractors = extractors
        self.graph = graph
        self.retriever = retriever
        self.generator = generator
        self.files = Path(settings.data_dir) / "files"  # named by job id; the original name is metadata only
        self.files.mkdir(mode=0o700, parents=True, exist_ok=True)

    # ---------- jobs ----------
    def run(self, job: Job, progress: Progress) -> tuple[Status, str | None, dict[str, Any]]:
        if job.kind == "delete":
            return self.delete(job)
        try:
            return self.ingest(job, progress)
        except Interrupted:
            raise
        except BaseException:
            self._discard_upload(job)
            raise

    def ingest(self, job: Job, progress: Progress = lambda stage, fraction: None) -> tuple[Status, str | None, dict[str, Any]]:
        """Add, replace or re-run one document. All slow work happens before the single write transaction."""
        run = _Run(progress)
        reindex = job.kind == "reindex"
        with run.stage("validate"):
            with self.db.connect() as con:
                if reindex:
                    previous = con.execute("SELECT * FROM documents WHERE id=?", (job.document_id,)).fetchone()
                    if previous is None:
                        raise IngestError("The document no longer exists")
                else:
                    previous = con.execute(
                        "SELECT * FROM documents WHERE filename=? AND access_group=?", (job.filename, job.access_group)
                    ).fetchone()
            path = self.files / (previous["stored_path"] if reindex else job.id)
            if not path.is_file():
                raise IngestError("The stored file is missing; upload it again")
            filename = previous["filename"] if reindex else job.filename
            media_type, digest = self.parser.validate(path, filename), sha256_file(path)
            if not reindex:
                with self.db.connect() as con:
                    same = con.execute(
                        "SELECT id FROM documents WHERE sha256=? AND access_group=?", (digest, job.access_group)
                    ).fetchone()
                if same:
                    self._discard_upload(job)
                    return "skipped", same["id"], run.detail()
        document_id = previous["id"] if previous else uuid4().hex

        with run.stage("parse"):
            parsed, hit = self.parser.parse(path, filename)
            run.hits["parse"] = int(hit)
        with run.stage("chunk"):
            chunks = self.parser.chunk(document_id, parsed)
        texts = [chunk.text for chunk in chunks]
        entities = self._extract(run, "entities", self.extractors.entities.extract, texts)
        relations = self._extract(run, "relations", self.extractors.relations.extract, texts, entities)
        with run.stage("embed"):
            before = self._embedding_hits()
            vectors: list[bytes] = []
            for start in range(0, len(texts), _EMBED_BATCH):
                batch = self.embedder.embed(texts[start : start + _EMBED_BATCH])
                vectors += [row.astype("<f4").tobytes() for row in batch]
                run.advance("embed", start + len(batch), len(texts))
            run.hits["embed"] = self._embedding_hits() - before
        rejected = sum(item.rejected for item in (*entities, *relations))
        run.counts |= {
            "chunks": len(chunks),
            "raw_entities": sum(len(item.entities) for item in entities),
            "raw_relations": sum(len(item.relations) for item in relations),
            "rejected": rejected,
        }
        warnings = list(parsed.warnings)
        if rejected:
            warnings.append(f"{rejected} extracted items were dropped because they did not match the text or the schema.")
        raw = [(e.model_dump_json(), r.model_dump_json()) for e, r in zip(entities, relations, strict=True)]

        run.progress("store", _STARTS["store"])  # no progress writes below: they would wait for this transaction
        with self.db.write() as con:
            con.execute("PRAGMA secure_delete=ON")
            if previous and not con.execute("SELECT 1 FROM documents WHERE id=?", (document_id,)).fetchone():
                self._purge(document_id, {digest}, {chunk.sha256 for chunk in chunks})
                raise IngestError("The document was deleted while it was being processed")
            with run.stage("store", report=False):
                self._store_document(con, document_id, job, filename, media_type, digest, path, parsed, warnings, previous)
                gone, fresh = self._store_chunks(con, document_id, chunks, raw)
                run.counts |= {"chunks_added": len(fresh), "chunks_removed": len(gone)}
            with run.stage("index", report=False):
                self._index(con, gone, [chunk for chunk in chunks if chunk.id in fresh], chunks, vectors)
            with run.stage("graph", report=False):
                run.counts["graph"] = self.graph.rebuild(con, {document_id})
            self._write_meta(con)
        if previous:
            if previous["stored_path"] != path.name:
                (self.files / previous["stored_path"]).unlink(missing_ok=True)
            self._purge(document_id, {previous["sha256"]}, set(gone.values()))
        else:
            self._purge(None, set(), set())
        return "done", document_id, run.detail()

    def delete(self, job: Job) -> tuple[Status, str | None, dict[str, Any]]:
        """Remove a document and everything derived from it. Done already counts as done."""
        run = _Run(lambda stage, fraction: None)
        with run.stage("delete", report=False), self.db.write() as con:
            con.execute("PRAGMA secure_delete=ON")
            document = con.execute("SELECT * FROM documents WHERE id=?", (job.document_id,)).fetchone()
            if document is None:
                return "done", job.document_id, run.detail()
            chunks = dict(con.execute("SELECT id, sha256 FROM chunks WHERE document_id=?", (job.document_id,)).fetchall())
            self._drop_fts(con, chunks)
            con.execute("DELETE FROM documents WHERE id=?", (job.document_id,))  # chunks and their derived rows cascade
            con.execute("DELETE FROM jobs WHERE document_id=? AND id<>? AND status NOT IN ('queued','running')", (job.document_id, job.id))
            run.counts |= {"chunks_removed": len(chunks), "graph": self.graph.rebuild(con, {job.document_id})}
            self._write_meta(con)
        (self.files / document["stored_path"]).unlink(missing_ok=True)
        self._purge(job.document_id, {document["sha256"]}, set(chunks.values()))
        return "done", job.document_id, run.detail()

    def rebuild(self) -> dict[str, Any]:
        """Derive the whole graph again from the stored raw extractions."""
        with self.db.write() as con:
            counts = self.graph.rebuild(con, None)
            self._write_meta(con)
        self._purge(None, set(), set())
        return counts

    def sweep_files(self) -> int:
        """Remove stored files that no document and no waiting job refers to (left by a crash)."""
        with self.db.connect() as con:
            known = {row[0] for row in con.execute(
                "SELECT stored_path FROM documents UNION SELECT id FROM jobs WHERE status IN ('queued','running')")}  # fmt: skip
        orphans = [path for path in self.files.iterdir() if path.name not in known]
        for path in orphans:
            path.unlink()
        return len(orphans)

    # ---------- ingest helpers ----------
    def _extract(self, run: _Run, stage: str, extract: Callable[..., tuple[T, bool]], *columns: list) -> list[T]:
        results, hits = [], 0
        with run.stage(stage), ThreadPoolExecutor(_LLM_WORKERS if self.llm else 1) as pool:
            for result, hit in pool.map(extract, *columns):  # leaving early cancels what has not started
                results.append(result)
                hits += hit
                run.advance(stage, len(results), len(columns[0]))
        run.hits[stage] = hits
        return results

    def _embedding_hits(self) -> int:
        return self.cache.stats().get("embedding", {}).get("hits", 0)

    def _store_document(
        self, con: sqlite3.Connection, document_id: str, job: Job, filename: str, media_type: str, digest: str, path: Path,
        parsed: ParsedDocument, warnings: list[str], previous: sqlite3.Row | None,
    ) -> None:  # fmt: skip
        stamp = now()
        values = {
            "id": document_id, "filename": filename, "title": parsed.title, "media_type": media_type, "sha256": digest,
            "size_bytes": path.stat().st_size, "access_group": previous["access_group"] if previous else job.access_group,
            "doc_date": parsed.metadata.get("doc_date"), "metadata_json": json.dumps(parsed.metadata), "parser": parsed.parser,
            "parser_version": parsed.parser_version, "stored_path": path.name, "warnings_json": json.dumps(warnings),
            "created_at": stamp, "updated_at": stamp,
        }  # fmt: skip
        updates = ",".join(f"{name}=excluded.{name}" for name in values if name not in ("id", "created_at"))
        con.execute(
            f"INSERT INTO documents({','.join(values)}) VALUES({','.join('?' * len(values))}) ON CONFLICT(id) DO UPDATE SET {updates}",
            list(values.values()),
        )

    def _store_chunks(
        self, con: sqlite3.Connection, document_id: str, chunks: list[Chunk], raw: list[tuple[str, str]]
    ) -> tuple[dict[str, str], set[str]]:
        """Write the difference to what is stored. Returns removed chunks (id -> sha256) and the ids of new ones."""
        old = dict(con.execute("SELECT id, sha256 FROM chunks WHERE document_id=?", (document_id,)).fetchall())
        new = {chunk.id: chunk.sha256 for chunk in chunks}
        gone = {chunk_id: digest for chunk_id, digest in old.items() if new.get(chunk_id) != digest}
        fresh = {chunk_id for chunk_id, digest in new.items() if old.get(chunk_id) != digest}
        self._drop_fts(con, gone)
        con.executemany("DELETE FROM chunks WHERE id=?", [(chunk_id,) for chunk_id in gone])
        columns = ("id", "document_id", "ordinal", "text", "sha256", "page", "page_end", "section", "kind", "token_count")
        con.executemany(
            f"INSERT INTO chunks({','.join(columns)}) VALUES({','.join(f':{name}' for name in columns)}) ON CONFLICT(id) DO UPDATE SET "
            "ordinal=excluded.ordinal, page=excluded.page, page_end=excluded.page_end, section=excluded.section, kind=excluded.kind",
            [chunk.model_dump() for chunk in chunks],
        )
        con.executemany(
            "INSERT INTO raw_extractions VALUES(?,?,?) ON CONFLICT(chunk_id) DO UPDATE SET "
            "entities_json=excluded.entities_json, relations_json=excluded.relations_json",
            [(chunk.id, *pair) for chunk, pair in zip(chunks, raw, strict=True)],
        )
        return gone, fresh

    def _index(self, con: sqlite3.Connection, gone: dict[str, str], fresh: list[Chunk], chunks: list[Chunk], vectors: list[bytes]):
        con.executemany("INSERT INTO chunks_fts(text, chunk_id) VALUES(?,?)", [(chunk.text, chunk.id) for chunk in fresh])
        con.executemany(
            "INSERT OR REPLACE INTO chunk_vectors VALUES(?,?,?,?)",
            [(chunk.id, self.embedder.name, len(vector) // 4, vector) for chunk, vector in zip(chunks, vectors, strict=True)],
        )

    @staticmethod
    def _drop_fts(con: sqlite3.Connection, chunk_ids: dict[str, str]) -> None:
        if chunk_ids:
            con.execute("INSERT INTO chunks_fts(chunks_fts, rank) VALUES('secure-delete', 1)")  # erase terms, not just hide them
            con.execute("DELETE FROM chunks_fts WHERE chunk_id IN (SELECT value FROM json_each(?))", (json.dumps(list(chunk_ids)),))

    def _write_meta(self, con: sqlite3.Connection) -> None:
        bump_index_version(con)
        values = {
            "embedder": self.embedder.name,
            "entity_extractor": self.extractors.entities.fingerprint,
            "relation_extractor": self.extractors.relations.fingerprint,
            "ontology_version": ontology.VERSION,
            "updated_at": now(),
        }
        con.executemany("INSERT OR REPLACE INTO meta VALUES(?,?)", list(values.items()))

    def _purge(self, document_id: str | None, file_hashes: set[str], chunk_hashes: set[str]) -> None:
        """Drop cached content that no stored document has any more. Answers depend on the index version: all are stale."""
        try:
            self.cache.clear("answer")
            if document_id:
                self.cache.invalidate(f"doc:{document_id}")
            with self.db.connect() as con:
                for table, hashes in (("documents", file_hashes), ("chunks", chunk_hashes)):
                    for digest in hashes:
                        if not con.execute(f"SELECT 1 FROM {table} WHERE sha256=? LIMIT 1", (digest,)).fetchone():
                            self.cache.invalidate(f"sha:{digest}")
                con.execute("PRAGMA wal_checkpoint(TRUNCATE)")  # the log still holds the removed pages
        except sqlite3.Error as exc:
            log.error("cache cleanup failed: %s", describe(exc))

    def _discard_upload(self, job: Job) -> None:
        if job.kind != "ingest":
            return
        with self.db.connect() as con:
            if con.execute("SELECT 1 FROM documents WHERE stored_path=?", (job.id,)).fetchone():
                return
        (self.files / job.id).unlink(missing_ok=True)
