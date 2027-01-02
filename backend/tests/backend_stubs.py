"""Small deterministic stand-ins for the other modules: every capitalised word is an entity, 'A uses B' a relation."""

import hashlib
import json
import re
from collections import defaultdict

from graphrag.app import assemble
from graphrag.cache.store import SqliteCache
from graphrag.config import Settings
from graphrag.db import Database
from graphrag.embeddings import HashingEmbedder
from graphrag.interfaces import IngestError
from graphrag.models import (
    Answer,
    Assertion,
    Block,
    Chunk,
    Citation,
    Community,
    Entity,
    EntityExtraction,
    Evidence,
    ParsedDocument,
    RawEntity,
    RawRelation,
    RelationExtraction,
    RetrievalResult,
    ScoredChunk,
    TraceStep,
)
from graphrag.pipeline import Extractors


def _id(*parts):
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


class StubParser:
    def __init__(self, cache):
        self.cache = cache

    def validate(self, path, filename):
        if not filename.endswith(".txt"):
            raise IngestError("Unsupported file type")
        return "text/plain"

    def parse(self, path, filename):
        data = path.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        text, hit = self.cache.get_or_compute("parse", {"sha": digest}, lambda: data.decode(), deps=[f"sha:{digest}"])
        blocks = [Block(text=part) for part in text.split("\n\n") if part.strip()]
        return ParsedDocument(title=filename, media_type="text/plain", blocks=blocks, parser="stub", parser_version="1"), hit

    def chunk(self, document_id, parsed):
        return [
            Chunk(
                id=_id(document_id, b.text),
                document_id=document_id,
                ordinal=i,
                text=b.text,
                sha256=hashlib.sha256(b.text.encode()).hexdigest(),
            )
            for i, b in enumerate(parsed.blocks)
        ]


class StubEntities:
    fingerprint = "stub-entities"

    def __init__(self, cache):
        self.cache = cache
        self.fail = None
        self.calls = 0

    def extract(self, text, *, title=None):
        if self.fail:
            raise self.fail
        self.calls += 1
        sha = hashlib.sha256(text.encode()).hexdigest()
        value, hit = self.cache.get_or_compute("entities", {"sha": sha}, lambda: self._compute(text), deps=[f"sha:{sha}"])
        return EntityExtraction.model_validate(value), hit

    def _compute(self, text):
        found = [RawEntity(name=m[0], type="PRODUCT", start=m.start(), end=m.end()) for m in re.finditer(r"\b[A-Z]\w+", text)]
        return EntityExtraction(entities=found, extractor="stub").model_dump()


class StubRelations:
    fingerprint = "stub-relations"

    def extract(self, text, entities, *, title=None):
        found = [
            RawRelation(
                source=m[1],
                source_type="PRODUCT",
                relation="USES",
                raw_predicate="uses",
                target=m[2],
                target_type="PRODUCT",
                quote=m[0],
                start=m.start(),
                end=m.end(),
            )
            for m in re.finditer(r"([A-Z]\w+) uses ([A-Z]\w+)", text)
        ]
        return RelationExtraction(relations=found, extractor="stub"), False


class StubGraph:
    def __init__(self, db):
        self.db = db
        self.fail = False

    def rebuild(self, con, touched_documents=None):
        for table in ("evidence", "mentions", "assertions", "entities"):
            con.execute(f"DELETE FROM {table}")
        rows = con.execute("SELECT r.*, c.document_id FROM raw_extractions r JOIN chunks c ON c.id=r.chunk_id").fetchall()
        for row in rows:
            at = (row["chunk_id"], row["document_id"])
            for e in json.loads(row["entities_json"])["entities"]:
                con.execute(
                    "INSERT OR IGNORE INTO entities VALUES(?,?,?,?,'[]')", (_id(e["name"]), e["type"], e["name"], e["name"])
                )
                values = (_id(*at, str(e["start"])), _id(e["name"]), *at, e["name"], e["start"], e["end"], 0.5, "stub")
                con.execute("INSERT INTO mentions VALUES(?,?,?,?,?,?,?,?,?)", values)
            for r in json.loads(row["relations_json"])["relations"]:
                a = _id(r["source"], r["target"])
                con.execute(
                    "INSERT OR IGNORE INTO assertions(id,subject_id,relation,raw_predicate,object_id,confidence) VALUES(?,?,?,?,?,0.5)",
                    (a, _id(r["source"]), r["relation"], "uses", _id(r["target"])),
                )
                values = (_id(a, *at, str(r["start"])), a, *at, r["quote"], r["start"], r["end"], 0.5, "stub")
                con.execute("INSERT INTO evidence VALUES(?,?,?,?,?,?,?,?,?)", values)
        if self.fail:
            raise RuntimeError("SECRETTEXT in an exception message")
        return {"entities": con.execute("SELECT COUNT(*) FROM entities").fetchone()[0]}

    def _rows(self, sql, groups):
        with self.db.connect() as con:
            return con.execute(sql, (json.dumps(sorted(groups)),)).fetchall()

    def entities(self, groups):
        seen = defaultdict(set)
        sql = """SELECT e.*, m.document_id d FROM entities e JOIN mentions m ON m.entity_id=e.id JOIN documents x ON x.id=m.document_id
                 WHERE x.access_group IN (SELECT value FROM json_each(?))"""
        rows = self._rows(sql, groups)
        for r in rows:
            seen[r["id"]].add(r["d"])
        return {r["id"]: Entity(id=r["id"], type=r["type"], name=r["name"], document_count=len(seen[r["id"]])) for r in rows}

    def entity(self, entity_id, groups):
        return self.entities(groups).get(entity_id)

    def search_entities(self, q, groups, type=None, limit=50):
        return [e for e in self.entities(groups).values() if q.lower() in e.name.lower() and type in (None, e.type)][:limit]

    def mentions(self, entity_id, groups, limit=50):
        sql = """SELECT m.*, x.title FROM mentions m JOIN documents x ON x.id=m.document_id
                 WHERE x.access_group IN (SELECT value FROM json_each(?))"""
        return [
            {"document_id": r["document_id"], "document_title": r["title"], "chunk_id": r["chunk_id"], "page": None}
            | {"surface": r["surface"], "context": r["surface"]}
            for r in self._rows(sql, groups)
            if r["entity_id"] == entity_id
        ]

    def assertions(self, groups, *, entity_ids=None, ids=None, relations=None, with_evidence=True):
        names = {i: e.name for i, e in self.entities(groups).items()}
        sql = """SELECT a.*, v.id vid, v.chunk_id, v.document_id, v.quote, x.title FROM assertions a JOIN evidence v ON v.assertion_id=a.id
                 JOIN documents x ON x.id=v.document_id WHERE x.access_group IN (SELECT value FROM json_each(?))"""
        out = {}
        for r in self._rows(sql, groups):
            if ids is not None and r["id"] not in ids or relations and r["relation"] not in relations:
                continue
            if entity_ids is not None and not entity_ids & {r["subject_id"], r["object_id"]}:
                continue
            a = out.setdefault(
                r["id"],
                Assertion(
                    id=r["id"],
                    subject_id=r["subject_id"],
                    subject=names[r["subject_id"]],
                    relation=r["relation"],
                    raw_predicate="uses",
                    object_id=r["object_id"],
                    object=names[r["object_id"]],
                    support=0,
                ),
            )
            a.support += 1
            if with_evidence:
                a.evidence.append(
                    Evidence(
                        id=r["vid"],
                        assertion_id=r["id"],
                        document_id=r["document_id"],
                        document_title=r["title"],
                        chunk_id=r["chunk_id"],
                        quote=r["quote"],
                        confidence=0.5,
                        extractor="stub",
                    )
                )
        return list(out.values())

    def possible_same_as(self, entity_id, groups):
        return []

    def conflicts(self, groups, entity_ids=None):
        return []

    def communities(self, groups, level=None):
        ids = sorted(self.entities(groups))
        names = " ".join(sorted(e.name for e in self.entities(groups).values()))
        return [Community(id="c0", level=0, title="All", summary=names, entity_ids=ids)] if ids else []

    def neighborhood(self, entity_id, groups, depth=1, limit=150):
        edges = self.assertions(groups, entity_ids={entity_id}, with_evidence=False)
        ids = {i for a in edges for i in (a.subject_id, a.object_id)} | {entity_id}
        nodes = [{"id": e.id, "name": e.name} for i, e in self.entities(groups).items() if i in ids]
        return {"nodes": nodes, "edges": [{"id": a.id} for a in edges], "truncated": False}

    def validate(self):
        return []


class StubRetriever:
    def __init__(self, db):
        self.db = db
        self.calls = 0

    def retrieve(self, question, principal, mode="auto", top_k=None, use_cache=True, intent=None, owner="", alternatives=()):
        self.calls += 1
        words = re.findall(r"\w+", question.lower())
        with self.db.connect() as con:
            rows = con.execute(
                "SELECT c.*, d.title FROM chunks c JOIN documents d ON d.id=c.document_id"
                " WHERE d.access_group IN (SELECT value FROM json_each(?)) ORDER BY c.id",
                (json.dumps(sorted(principal.groups)),),
            ).fetchall()
        chunks = []
        for row in map(dict, rows):
            title = row.pop("title")
            if any(w in row["text"].lower() for w in words):
                chunks.append(ScoredChunk(chunk=Chunk(**row), document_title=title, score=1.0))
        return RetrievalResult(question=question, mode="hybrid", chunks=chunks, trace=[TraceStep(stage="keyword", ms=1.0)])


class StubGenerator:
    name = "stub"
    fail = None

    def answer(self, result, principal, intent=None):
        if self.fail:
            raise self.fail
        citations = [
            Citation(
                n=i, document_id=c.chunk.document_id, document_title=c.document_title, chunk_id=c.chunk.id, quote=c.chunk.text
            )
            for i, c in enumerate(result.chunks, 1)
        ]
        text = " ".join(c.quote for c in citations)
        return Answer(
            question=result.question, text=text or "No evidence", abstained=not citations, citations=citations, generator="stub"
        )


def stub_services(data_dir, **settings):
    config = Settings(_env_file=None, data_dir=data_dir, max_upload_mb=1, **settings)
    db = Database(config.db_path)
    cache = SqliteCache(config.cache_path)
    return assemble(
        config,
        db=db,
        cache=cache,
        embedder=HashingEmbedder(cache),
        llm=None,
        parser=StubParser(cache),
        extractors=Extractors(StubEntities(cache), StubRelations()),
        graph=StubGraph(db),
        retriever=StubRetriever(db),
        generator=StubGenerator(),
    )
