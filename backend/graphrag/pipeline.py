"""Ingestion, deletion and question answering: the only module that sees all the others."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import sqlite3
import time
import unicodedata
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from functools import partial
from pathlib import Path
from typing import Any, BinaryIO, NamedTuple, TypeVar

from . import ontology
from .config import Settings
from .db import Database, bump_index_version, now
from .generation.text import squash
from .interfaces import (
    LLM,
    Cache,
    ConversationStore,
    Embedder,
    EntityExtractor,
    Generator,
    GraphStore,
    IngestError,
    IntentClassifier,
    Parser,
    RelationExtractor,
    Retriever,
)  # fmt: skip
from .jobs import Interrupted, Job, JobRunner, JobStore, Progress, Status
from .llm import collect_usage
from .models import Answer, Chunk, Intent, ParsedDocument, Principal, QueryResponse, RetrievalResult, TraceStep
from .security.audit import describe
from .security.principals import LOCAL_ADMIN
from .understanding import Understander
from .understanding.steps import first_step, joined, with_evidence

log = logging.getLogger(__name__)
T = TypeVar("T")

_EMBED_BATCH = 64
_LLM_WORKERS = 4
# Share of the progress bar at which each stage starts.
_STARTS = {"validate": 0.0, "parse": 0.02, "chunk": 0.15, "entities": 0.17, "relations": 0.45, "embed": 0.75, "store": 0.9}
_ENDS = dict(zip(_STARTS, [*list(_STARTS.values())[1:], 1.0], strict=True))
_RETRIEVAL_SETTINGS = (
    "rrf_k", "ppr_damping", "ppr_passage_weight", "max_seeds", "max_hops", "context_tokens", "abstain_dense", "abstain_coverage",
    "understand", "judge",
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
        self.counts: dict[str, int] = {}
        self.graph: dict[str, Any] = {}
        self.removed_hashes: set[str] = set()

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
        return {"timings_ms": self.timings, "cache_hits": self.hits, "counts": self.counts, "graph": self.graph}


def sha256_file(path: Path) -> str:
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def document_id_for(filename: str, access_group: str) -> str:
    """Stable, because ties in ranking are broken by id: the same files must give the same answers in every index."""
    return hashlib.sha256(json.dumps([access_group, filename]).encode()).hexdigest()[:32]


def clean_filename(filename: str) -> str:
    """Display name only; it is never used as a path."""
    name = unicodedata.normalize("NFC", re.split(r"[/\\]", filename)[-1])
    name = "".join(c for c in name if unicodedata.category(c)[0] != "C").strip()
    stem, suffix = os.path.splitext(name)
    return (stem[: 200 - len(suffix[:20])] + suffix[:20]) or "unnamed"


def empty_logs(settings: Settings) -> None:
    """The write-ahead logs still hold text that was removed from the databases."""
    for path in (settings.db_path, settings.cache_path):
        with closing(sqlite3.connect(path, timeout=1)) as con:
            con.execute("PRAGMA wal_checkpoint(TRUNCATE)")


# In a batch of new files the graph is refreshed once this many times its own cost has passed: about a tenth of the time.
_GRAPH_SPACING = 10
MAX_STEPS = 2  # how often a question may be taken apart
_EXPIRE_EVERY_S = 86_400


class Pipeline:
    def __init__(
        self, settings: Settings, db: Database, cache: Cache, embedder: Embedder, llm: LLM | None, parser: Parser,
        extractors: Extractors, graph: GraphStore, retriever: Retriever, generator: Generator,
        intents: IntentClassifier, conversations: ConversationStore,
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
        self.intents = intents
        self.conversations = conversations
        self.understander = Understander(settings, db, cache, llm)
        self._expired_at = float("-inf")
        self.jobs = JobStore(db)
        self._graph_ms = 0.0  # cost and end of the last rebuild
        self._graph_at = float("-inf")
        self.files = Path(settings.data_dir) / "files"  # named by job id; the original name is metadata only
        self.files.mkdir(mode=0o700, parents=True, exist_ok=True)

    # ---------- files coming in ----------
    def receive(self, source: BinaryIO, filename: str, principal: str, access_group: str) -> Job:
        """Store one file under a generated name and check it. The job is 'failed', or 'running' and not yet queued."""
        name = clean_filename(filename)
        job = self.jobs.create("ingest", principal, access_group, filename=name, status="running", stage="validate")
        path, part = self.files / job.id, self.files / f"{job.id}.part"
        limit = self.settings.max_upload_mb * 1024 * 1024
        error = "The file could not be stored"
        try:
            size = 0
            with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as target:
                while block := source.read(1024 * 1024):
                    size += len(block)
                    if size > limit:
                        raise IngestError(f"The file is larger than {self.settings.max_upload_mb} MB")
                    target.write(block)
            self.parser.validate(part, name)
            part.rename(path)
            return job
        except IngestError as exc:
            error = str(exc)
        except Exception as exc:
            log.error("upload failed: %s", describe(exc))
        part.unlink(missing_ok=True)
        self.jobs.update(job.id, status="failed", error=error, stage=None)
        return job.model_copy(update={"status": "failed", "error": error, "stage": None})

    def ingest_path(
        self, path: Path, access_group: str = "default", principal: str = LOCAL_ADMIN, more_to_come: bool = False
    ) -> Job:
        """Copy and ingest a local file in the calling thread. Look at the returned job's status.
        With `more_to_come` the graph may lag behind: call settle_graph() after the last file."""
        with open(path, "rb") as source:
            job = self.receive(source, Path(path).name, principal, access_group)
        if job.status == "failed":
            return job
        return JobRunner(self.jobs, lambda job, progress: self.run(job, progress, more_to_come)).run(job)

    # ---------- jobs ----------
    def run(self, job: Job, progress: Progress, more_to_come: bool = False) -> tuple[Status, str | None, dict[str, Any]]:
        if job.kind == "delete":
            return self.delete(job)
        try:
            return self.ingest(job, progress, more_to_come)
        except Interrupted:
            raise
        except BaseException:
            self._discard_upload(job)
            raise

    def ingest(
        self, job: Job, progress: Progress = lambda stage, fraction: None, more_to_come: bool = False
    ) -> tuple[Status, str | None, dict[str, Any]]:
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
        document_id = previous["id"] if previous else document_id_for(job.filename, job.access_group)

        with run.stage("parse"):
            parsed, hit = self.parser.parse(path, filename)
            run.hits["parse"] = int(hit)
        with run.stage("chunk"):
            chunks = self.parser.chunk(document_id, parsed)
        texts = [chunk.text for chunk in chunks]
        extract_entities = partial(self.extractors.entities.extract, title=parsed.title)
        extract_relations = partial(self.extractors.relations.extract, title=parsed.title)
        entities = self._extract(run, "entities", extract_entities, texts)
        relations = self._extract(run, "relations", extract_relations, texts, entities)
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
            deleted = previous and not con.execute("SELECT 1 FROM documents WHERE id=?", (document_id,)).fetchone()
            if not deleted:
                with run.stage("store", report=False):
                    self._store_document(con, document_id, job, filename, media_type, digest, path, parsed, warnings, previous)
                    gone, fresh = self._store_chunks(con, document_id, chunks, raw)
                    run.counts |= {"chunks_added": len(fresh), "chunks_removed": len(gone)}
                    run.removed_hashes = set(gone.values())
                    if self._answers_cite(con, document_id, gone):
                        self.conversations.forget_document(con, document_id)
                with run.stage("index", report=False):
                    self._index(con, [chunk for chunk in chunks if chunk.id in fresh], chunks, vectors)
                with run.stage("graph", report=False):
                    if previous is None and (more_to_come or self._files_waiting(con)) and not self._graph_due():
                        con.execute("INSERT OR REPLACE INTO meta VALUES('graph_stale','1')")
                        run.graph = {"deferred": True}
                    else:
                        run.graph = self._rebuild_graph(con, {document_id})
                self._write_meta(con)
        if deleted:  # by a request that ran during the slow stages: what they cached must go too
            self._purge(document_id, {digest}, {chunk.sha256 for chunk in chunks})
            raise IngestError("The document was deleted while it was being processed")
        if previous:
            if previous["stored_path"] != path.name:
                (self.files / previous["stored_path"]).unlink(missing_ok=True)
            self._purge(document_id, {previous["sha256"]}, run.removed_hashes)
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
            self.conversations.forget_document(con, job.document_id)
            con.execute("DELETE FROM documents WHERE id=?", (job.document_id,))  # chunks and their derived rows cascade
            con.execute(
                "DELETE FROM jobs WHERE (document_id=? OR (document_id IS NULL AND filename=? AND access_group=?)) AND id<>?"
                " AND status NOT IN ('queued','running')",  # a refused upload of a new version has the name but no document
                (job.document_id, document["filename"], document["access_group"], job.id),
            )
            con.execute("UPDATE jobs SET filename=NULL WHERE id=?", (job.id,))
            run.counts["chunks_removed"] = len(chunks)
            run.graph = self._rebuild_graph(con, {job.document_id})
            self._write_meta(con)
        (self.files / document["stored_path"]).unlink(missing_ok=True)
        self._purge(job.document_id, {document["sha256"]}, set(chunks.values()))
        return "done", job.document_id, run.detail()

    def rebuild(self) -> dict[str, Any]:
        """Derive the whole graph again from the stored raw extractions."""
        with self.db.write() as con:
            counts = self._rebuild_graph(con, None)
            self._write_meta(con)
        self._purge(None, set(), set())
        return counts

    def _rebuild_graph(self, con: sqlite3.Connection, touched: set[str] | None) -> dict[str, Any]:
        started = time.perf_counter()
        counts = self.graph.rebuild(con, touched)
        con.execute("DELETE FROM meta WHERE key='graph_stale'")
        self._graph_at = time.perf_counter()
        self._graph_ms = (self._graph_at - started) * 1000
        return counts

    def _graph_due(self) -> bool:
        return (time.perf_counter() - self._graph_at) * 1000 >= _GRAPH_SPACING * self._graph_ms

    @staticmethod
    def _files_waiting(con: sqlite3.Connection) -> bool:
        return con.execute("SELECT 1 FROM jobs WHERE status='queued' AND kind='ingest' LIMIT 1").fetchone() is not None

    def graph_is_stale(self) -> bool:
        with self.db.connect() as con:
            return con.execute("SELECT 1 FROM meta WHERE key='graph_stale'").fetchone() is not None

    def settle_graph(self) -> None:
        """Bring the graph up to date after a batch. The mark is stored, so a crash in between is caught up later."""
        if self.graph_is_stale():
            self.rebuild()

    def idle(self) -> None:
        """Called by the job runner whenever its queue is empty."""
        self.settle_graph()
        if time.monotonic() - self._expired_at >= _EXPIRE_EVERY_S:
            self.expire()

    def expire(self) -> int:
        """Delete conversations and facts that are past their retention time."""
        self._expired_at = time.monotonic()
        removed = self.conversations.expire()
        if removed:  # whose they were is not reported, and saved questions are cheap to work out again
            for stage in ("answer", "retrieval"):
                self.cache.clear(stage)
            empty_logs(self.settings)
        return removed

    def forget_saved(self, owner: str) -> None:
        """Remove what the cache and the write-ahead logs still hold of a user's conversations."""
        try:
            self.cache.invalidate(f"user:{owner}")
            empty_logs(self.settings)
        except sqlite3.Error as exc:
            log.error("cache cleanup failed: %s", describe(exc))

    def validate(self) -> list[str]:
        """Problems between the tables and files this module writes; [] when sound."""
        checks = {
            "chunks missing from the keyword index": "SELECT COUNT(*) FROM chunks WHERE id NOT IN (SELECT chunk_id FROM chunks_fts)",
            "keyword index rows without a chunk": "SELECT COUNT(*) FROM chunks_fts WHERE chunk_id NOT IN (SELECT id FROM chunks)",
            "chunks without a vector of the current embedder (reindex their documents)":
                "SELECT COUNT(*) FROM chunks WHERE id NOT IN (SELECT chunk_id FROM chunk_vectors WHERE model=?)",
            "chunks without a stored extraction": "SELECT COUNT(*) FROM chunks WHERE id NOT IN (SELECT chunk_id FROM raw_extractions)",
        }  # fmt: skip
        problems = ["the graph lags behind the documents (run rebuild)"] if self.graph_is_stale() else []
        with self.db.connect() as con:
            for label, sql in checks.items():
                count = con.execute(sql, (self.embedder.name,) if "?" in sql else ()).fetchone()[0]
                if count:
                    problems.append(f"{count} {label}")
            for row in con.execute("SELECT id, stored_path, sha256 FROM documents"):
                path = self.files / row["stored_path"]
                if not path.is_file() or sha256_file(path) != row["sha256"]:
                    problems.append(f"document {row['id']}: the stored file is missing or changed")
        return problems

    def sweep_files(self) -> int:
        """Remove stored files that no document and no waiting job refers to (left by a crash)."""
        with self.db.connect() as con:
            known = {row[0] for row in con.execute(
                "SELECT stored_path FROM documents UNION SELECT id FROM jobs WHERE status IN ('queued','running')")}  # fmt: skip
        orphans = [path for path in self.files.iterdir() if path.name not in known]
        for path in orphans:
            path.unlink()
        return len(orphans)

    # ---------- questions ----------
    def classify(self, message: str, has_history: bool = False) -> Intent:
        """A model may be asked when the local rules are unsure; the same message does not pay for that twice."""
        if self.llm is None:
            return self.intents.classify(message, has_history=has_history)
        key = {"message": message, "has_history": has_history, "classifier": self.intents.fingerprint}
        if stored := self.cache.get("intent", key):
            return Intent.model_validate(stored)
        intent = self.intents.classify(message, has_history=has_history)
        if intent.source == "llm":  # a failed call is tried again next time
            self.cache.put("intent", key, intent.model_dump(mode="json"), ttl=self.settings.answer_ttl_s)
        return intent

    def query(
        self, question: str, principal: Principal, mode: str = "auto", top_k: int | None = None, use_cache: bool = True,
        intent: Intent | None = None, owner: str = "", steps: int | None = None,
    ) -> QueryResponse:  # fmt: skip
        """Retrieve, answer, and remember exact repeats for the same reader and index version. The question has to stand
        on its own. `intent` chooses the strategy in 'auto' mode only: a mode that the user picked is used as it is.
        `owner` names the user whose conversation asks: what is saved for it is not shared, and forget_saved() removes it."""
        started = time.perf_counter()
        understanding = self.understander.understand(question, principal, use_cache, owner)
        understood_ms = (time.perf_counter() - started) * 1000
        if mode == "auto" and (intent is None or understanding.question != question):
            again = self.classify(understanding.question)  # the clean question shows better what is asked than the typed one
            if intent is None or again.gate == "question" and again.source != "default":
                intent = again if intent is None else again.model_copy(update={"needs_history": intent.needs_history})
        question = understanding.question
        depth = MAX_STEPS if steps is None else steps
        plan = intent if mode == "auto" else None
        version = self.db.index_version()
        key = {
            "question": " ".join(unicodedata.normalize("NFC", question).split()), "mode": mode, "alternatives": understanding.alternatives,
            "top_k": top_k or self.settings.top_k, "index_version": version,
            "generator": self.generator.name, "embedder": self.embedder.name,
            "settings": {name: getattr(self.settings, name) for name in _RETRIEVAL_SETTINGS},
            "plan": [plan.route, plan.source, plan.comparison] if plan else None, "steps": depth,
        }  # fmt: skip
        if owner:
            key["owner"] = owner
        if use_cache and (stored := self.cache.get("answer", key, scope=principal.scope_key)):
            trace = [
                step.model_copy(update={"ms": 0.0, "cache_hit": True, "detail": {**step.detail, "computed_ms": step.ms}})
                for step in map(TraceStep.model_validate, stored["trace"])
            ]
            elapsed = (time.perf_counter() - started) * 1000
            return QueryResponse(
                answer=Answer.model_validate(stored["answer"]), retrieval=RetrievalResult.model_validate(stored["retrieval"]),
                trace=[TraceStep(stage="answer_cache", ms=elapsed, cache_hit=True), *trace],
                answer_cache_hit=True, total_ms=elapsed, intent=intent, understanding=understanding,
            )  # fmt: skip
        with collect_usage() as usage:
            result = self.retriever.retrieve(question, principal, mode, top_k, use_cache, intent=plan, owner=owner,
                                             alternatives=understanding.alternatives)  # fmt: skip
            generating = time.perf_counter()
            answer = self.generator.answer(result, principal, plan)
            generated_ms = (time.perf_counter() - generating) * 1000
            stepped = None
            if answer.abstained and self.llm is None and mode == "auto" and depth > 0:
                stepping = time.perf_counter()
                if stepped := self._in_steps(question, principal, top_k, use_cache, owner, depth - 1):
                    answer, result = stepped[0], with_evidence(result, stepped[1])
                stepped_ms = (time.perf_counter() - stepping) * 1000
        trace = [
            TraceStep(stage="understanding", ms=understood_ms, detail={
                "method": understanding.method, "corrections": len(understanding.corrections),
                "alternatives": len(understanding.alternatives)}),
            *result.trace,
            TraceStep(stage="context", ms=0.0, detail={
                "chunks": len(result.chunks), "assertions": len(result.assertions), "paths": len(result.paths),
                "communities": len(result.communities), "timed_with": "generation"}),
            TraceStep(stage="generation", ms=generated_ms, cache_hit=False, detail={
                "generator": answer.generator, "claims": len(answer.claims), "abstained": answer.abstained}),
            TraceStep(stage="citations", ms=0.0, detail={
                "citations": len(answer.citations), "dropped_claims": answer.dropped_claims, "timed_with": "generation"}),
        ]  # fmt: skip
        if stepped:
            trace.append(TraceStep(stage="steps", ms=stepped_ms, detail={"steps": len(answer.claims)}))
        if use_cache and self.db.index_version() == version:
            value = {
                "answer": answer.model_dump(mode="json"), "retrieval": result.model_dump(mode="json"),
                "trace": [step.model_dump(mode="json") for step in trace], "_llm": bool(usage),
            }  # fmt: skip
            self.cache.put("answer", key, value, scope=principal.scope_key, ttl=self.settings.answer_ttl_s,
                           deps=[f"user:{owner}"] if owner else [])  # fmt: skip
        return QueryResponse(
            answer=answer,
            retrieval=result,
            trace=trace,
            usage=usage,
            intent=intent,
            understanding=understanding,
            total_ms=(time.perf_counter() - started) * 1000,
        )

    def _in_steps(
        self, question: str, principal: Principal, top_k: int | None, use_cache: bool, owner: str, depth: int
    ) -> tuple[Answer, list[RetrievalResult]] | None:
        """Answer a part first and put its answer in its place. Both steps are quoted, and the whole is marked as inferred."""
        step = first_step(question)
        if step is None:
            return None
        first = self.query(step.first, principal, "auto", top_k, use_cache, owner=owner, steps=depth)
        if first.answer.abstained or not (name := self._named(first.answer, question, step.kinds, principal)):
            return None
        then = f"{question[: step.start]}{name}{question[step.end :]}"
        second = self.query(then, principal, "auto", top_k, use_cache, owner=owner, steps=depth)
        if second.answer.abstained:
            return None
        return joined(question, [(step.first, name, first.answer), (then, None, second.answer)]), [
            first.retrieval,
            second.retrieval,
        ]

    def _named(self, answer: Answer, question: str, kinds: frozenset[str] | None, principal: Principal) -> str | None:
        """The one thing of the right kind that the answer names and the question does not; None when there are several."""
        # A fact from the graph says it in few words; a quoted sentence may name others by the way.
        said, asked = squash(answer.text if not answer.text.startswith("“") else answer.citations[0].quote), squash(question)
        found = {
            e.id: e.name
            for e in self.graph.entities(principal.groups).values()
            if (kinds is None or e.type in kinds)
            and any(squash(n) in said for n in (e.name, *e.aliases))
            and not any(squash(n) in asked for n in (e.name, *e.aliases))
        }
        names = [n for n in found.values() if not any(n != o and squash(n) in squash(o) for o in found.values())]
        return names[0] if len(names) == 1 else None

    # ---------- ingest helpers ----------
    @staticmethod
    def _answers_cite(con: sqlite3.Connection, document_id: str, chunk_ids: Iterable[str]) -> bool:
        """Does a stored conversation show text from one of these passages? A turn that rests on the document without citing it
        only took a name from it, and does not say from which passage."""
        if not (ids := list(chunk_ids)):
            return False
        rows = con.execute(
            "SELECT 1 FROM turns t JOIN turn_documents d ON d.turn_id=t.id WHERE d.document_id=? AND (instr(t.answer_json, ?)=0"
            " OR EXISTS(SELECT 1 FROM json_each(?) WHERE instr(t.answer_json, value))) LIMIT 1",
            (document_id, document_id, json.dumps(ids)),
        )
        return rows.fetchone() is not None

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

    def _index(self, con: sqlite3.Connection, fresh: list[Chunk], chunks: list[Chunk], vectors: list[bytes]):
        con.executemany("INSERT INTO chunks_fts(text, chunk_id) VALUES(?,?)", [(chunk.text, chunk.id) for chunk in fresh])
        con.executemany(
            "INSERT OR REPLACE INTO chunk_vectors VALUES(?,?,?,?)",
            [(chunk.id, self.embedder.name, len(vector) // 4, vector) for chunk, vector in zip(chunks, vectors, strict=True)],
        )

    @staticmethod
    def _drop_fts(con: sqlite3.Connection, chunk_ids: dict[str, str]) -> None:
        if chunk_ids:
            con.execute("INSERT INTO chunks_fts(chunks_fts, rank) VALUES('secure-delete', 1)")  # erase terms, not just hide them
            con.execute(
                "DELETE FROM chunks_fts WHERE chunk_id IN (SELECT value FROM json_each(?))", (json.dumps(list(chunk_ids)),)
            )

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
            for stage in ("answer", "retrieval"):
                self.cache.clear(stage)
            if document_id:
                self.cache.invalidate(f"doc:{document_id}")
            with self.db.connect() as con:
                for table, hashes in (("documents", file_hashes), ("chunks", chunk_hashes)):
                    for digest in hashes:
                        if not con.execute(f"SELECT 1 FROM {table} WHERE sha256=? LIMIT 1", (digest,)).fetchone():
                            self.cache.invalidate(f"sha:{digest}")
            empty_logs(self.settings)
        except sqlite3.Error as exc:
            log.error("cache cleanup failed: %s", describe(exc))

    def _discard_upload(self, job: Job) -> None:
        if job.kind != "ingest":
            return
        with self.db.connect() as con:
            if con.execute("SELECT 1 FROM documents WHERE stored_path=?", (job.id,)).fetchone():
                return
        (self.files / job.id).unlink(missing_ok=True)
