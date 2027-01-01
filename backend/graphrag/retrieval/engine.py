"""Hybrid retrieval: keyword, vector and graph legs fused by reciprocal rank, plus paths and communities."""

from __future__ import annotations

import json
import sqlite3
import threading
from collections import OrderedDict
from collections.abc import Iterable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cached_property
from itertools import chain, zip_longest
from time import perf_counter
from typing import Any, get_args

import numpy as np

from ..config import Settings
from ..db import Database
from ..interfaces import Cache, Embedder, GraphStore
from ..models import (
    Assertion,
    Chunk,
    Community,
    GraphPath,
    LinkedEntity,
    Mode,
    Principal,
    RetrievalResult,
    ScoredChunk,
    TraceStep,
)  # fmt: skip
from .linking import NameIndex
from .paths import EdgeScorer, Path, find_paths
from .router import route
from .text import content_terms, fts_query, normalise, term_coverage, tokens

LEG_LIMIT = 50
TOP_ASSERTIONS = 10
TOP_COMMUNITIES = 8
DUPLICATE_COSINE = 0.95
MAX_SCOPES = 4  # matrices kept in memory

LEGS = {
    "keyword": ("keyword",),
    "vector": ("vector",),
    "hybrid": ("keyword", "vector"),
    "local": ("keyword", "vector", "graph"),
    "multi_hop": ("keyword", "vector", "graph", "path"),
    "global": ("keyword", "vector", "community"),
}
LEG_NAMES = ("keyword", "vector", "graph", "path", "community")
LINKED_MODES = ("auto", "local", "multi_hop", "global")


@dataclass
class _Scope:
    """What one set of groups can see at one index version."""

    visible: set[str]  # chunk ids
    ids: list[str]  # chunks that have a vector, in matrix order
    position: dict[str, int]
    matrix: np.ndarray
    names: NameIndex | None = None


class _Query:
    """One question; the embedding and similarities are computed only if a stage needs them."""

    def __init__(self, text: str, embedder: Embedder, scope: _Scope, groups: frozenset[str]):
        self.text, self.embedder, self.scope, self.groups = text, embedder, scope, groups
        self.terms = content_terms(text)

    @cached_property
    def vector(self) -> np.ndarray:
        return self.embedder.embed([self.text])[0]

    @cached_property
    def similarities(self) -> np.ndarray:
        return self.scope.matrix @ self.vector

    def similarity(self, chunk_id: str) -> float:
        i = self.scope.position.get(chunk_id)
        return -1.0 if i is None else float(self.similarities[i])


class _Trace:
    def __init__(self) -> None:
        self.steps: list[TraceStep] = []

    @contextmanager
    def step(self, stage: str) -> Iterator[dict[str, Any]]:
        detail: dict[str, Any] = {}  # counts and ids only, never text
        start = perf_counter()
        yield detail
        self.steps.append(TraceStep(stage=stage, ms=(perf_counter() - start) * 1000, detail=detail))


class RetrievalEngine:
    def __init__(self, settings: Settings, db: Database, graph: GraphStore, embedder: Embedder, cache: Cache,
                 leg_weights: Mapping[str, float] | None = None):  # fmt: skip
        """leg_weights overrides the RRF weight per leg (default 1.0); 0 switches the leg off. For damping, passage weight,
        seeds and hops pass a changed copy of Settings."""
        unknown = set(leg_weights or ()) - set(LEG_NAMES)
        if unknown:
            raise ValueError(f"unknown legs: {sorted(unknown)}")
        self.settings, self.db, self.graph, self.embedder, self.cache = settings, db, graph, embedder, cache
        self.weights = dict.fromkeys(LEG_NAMES, 1.0) | dict(leg_weights or {})
        self._scopes: OrderedDict[tuple[int, frozenset[str]], _Scope] = OrderedDict()
        self._lock = threading.Lock()

    def retrieve(
        self, question: str, principal: Principal, mode: str = "auto", top_k: int | None = None, use_cache: bool = True
    ) -> RetrievalResult:
        if mode not in get_args(Mode):
            raise ValueError(f"unknown retrieval mode: {mode}")
        top_k = max(1, min(top_k or self.settings.top_k, LEG_LIMIT))
        text = normalise(question)
        start = perf_counter()
        version = self.db.index_version()
        key = self._cache_key(text, principal, mode, top_k, version)
        if use_cache:
            hit = self.cache.get("retrieval", key, scope=principal.scope_key)
            if hit is not None:
                result = RetrievalResult.model_validate(hit)
                # The stored timings belong to the earlier run, so they are summed and labelled, not replayed.
                detail = {
                    "mode": result.mode,
                    "reason": next((s.detail["reason"] for s in result.trace if s.stage == "router"), None),
                    "computed_ms": sum(s.ms for s in result.trace),
                }
                ms = (perf_counter() - start) * 1000
                result.trace = [TraceStep(stage="retrieval", ms=ms, cache_hit=True, detail=detail)]
                return result
        result = self._run(text, principal.groups, mode, top_k, version)
        # A commit during the run may have mixed two index versions; such a result is not stored.
        if use_cache and self.db.index_version() == version:
            value = result.model_dump(mode="json")
            self.cache.put("retrieval", key, value, scope=principal.scope_key, deps=self._dependencies(result))
        return result

    def _cache_key(self, text: str, principal: Principal, mode: str, top_k: int, version: int) -> dict[str, Any]:
        s = self.settings
        return {
            "question": text, "mode": mode, "top_k": top_k, "index_version": version, "embedder": self.embedder.name,
            "weights": self.weights, "rrf_k": s.rrf_k, "damping": s.ppr_damping, "passage_weight": s.ppr_passage_weight,
            "max_seeds": s.max_seeds, "max_hops": s.max_hops,
            "groups": sorted(principal.groups),  # scope_key joins with "|", which a group name might contain
        }  # fmt: skip

    def _dependencies(self, result: RetrievalResult) -> set[str]:
        """Documents whose text is in the result, so that deleting one also drops the cached copy."""
        shown = chain(result.assertions, *(p.assertions for p in result.paths))
        docs = {c.chunk.document_id for c in result.chunks} | {e.document_id for a in shown for e in a.evidence}
        ids = [i for c in result.communities for i in c.evidence_ids]
        if ids:
            with self.db.connect() as con:
                sql = "SELECT DISTINCT document_id FROM evidence WHERE id IN (SELECT value FROM json_each(?))"
                docs |= {r[0] for r in con.execute(sql, (json.dumps(ids),))}
        return {f"doc:{d}" for d in docs}

    # ---------- one retrieval ----------
    def _run(self, text: str, groups: frozenset[str], mode: str, top_k: int, version: int) -> RetrievalResult:
        trace = _Trace()
        scope = self._scope(version, groups)
        q = _Query(text, self.embedder, scope, groups)
        links: list[LinkedEntity] = []
        if mode in LINKED_MODES:
            with trace.step("entity_linking") as d:
                links = self._link(q)
                d["entities"] = [{"id": x.entity.id, "method": x.method, "score": round(x.score, 4)} for x in links]
        with trace.step("router") as d:
            d["requested"] = mode
            mode, d["reason"] = route(text, links) if mode == "auto" else (mode, "requested")
            d["mode"] = mode

        result = RetrievalResult(question=text, mode=mode, entities=links)
        on = [leg for leg in LEGS[mode] if self.weights[leg] > 0]
        legs: dict[str, list[str]] = {}
        with self.db.connect() as con:
            if "keyword" in on:
                with trace.step("keyword") as d:
                    legs["keyword"] = self._keyword(con, q)
                    d.update(terms=len(q.terms), hits=len(legs["keyword"]))
            if mode != "keyword":
                # Runs even with the leg switched off: abstention, passage reset and path scoring need the similarities.
                with trace.step("vector") as d:
                    dense = self._dense(q)
                    if "vector" in on:
                        legs["vector"] = dense
                    d.update(hits=len(dense), vectors=len(scope.ids), fused="vector" in on)
                if len(scope.ids):
                    result.top_dense_score = float(q.similarities.max())
            if "graph" in on:
                with trace.step("graph_ppr") as d:
                    legs["graph"] = self._ppr(q, links, dense)
                    d.update(seeds=len(links), hits=len(legs["graph"]))
            scorer = None
            if mode in ("local", "multi_hop") and links:
                scorer = EdgeScorer(self.graph, groups, self.embedder, q.vector, q.terms)
            if "path" in on:
                with trace.step("paths") as d:
                    result.paths = self._paths(q, links, scorer) if scorer else []
                    legs["path"] = self._path_chunks(q, result.paths)
                    d.update(paths=[[a.id for a in p.assertions] for p in result.paths], hits=len(legs["path"]))
                    d["edges_skipped"] = scorer.dropped if scorer else 0
            if "community" in on:
                with trace.step("communities") as d:
                    result.communities, considered = self._communities(q)
                    legs["community"] = self._community_chunks(con, q, result.communities)
                    d.update(considered=considered, chosen=[c.id for c in result.communities], hits=len(legs["community"]))
            with trace.step("fusion") as d:
                fused = self._fuse(legs)
                d.update(legs={k: len(v) for k, v in legs.items()}, candidates=len(fused))
            with trace.step("evidence") as d:
                result.chunks, collapsed = self._load(con, q, fused, top_k)
                if scorer:
                    result.assertions = self._seed_assertions(q, links, scorer)
                result.term_coverage = term_coverage(q.terms, [c.chunk.text for c in result.chunks])
                d.update(chunks=[c.chunk.id for c in result.chunks], duplicates=collapsed, assertions=len(result.assertions))
        result.trace = trace.steps
        return result

    def _scope(self, version: int, groups: frozenset[str]) -> _Scope:
        with self._lock:
            scope = self._scopes.get((version, groups))
            if scope is None:
                for old in [k for k in self._scopes if k[0] != version]:
                    del self._scopes[old]
                scope = self._scopes[version, groups] = self._load_scope(groups)
                if len(self._scopes) > MAX_SCOPES:
                    self._scopes.popitem(last=False)
            self._scopes.move_to_end((version, groups))
            return scope

    def _load_scope(self, groups: frozenset[str]) -> _Scope:
        # Vectors of another model are not comparable, so they are left out until the document is re-embedded.
        with self.db.connect() as con:
            rows = con.execute(
                """SELECT c.id, v.vector FROM chunks c JOIN documents d ON d.id = c.document_id
                   LEFT JOIN chunk_vectors v ON v.chunk_id = c.id AND v.model = ? AND v.dim = ?
                   WHERE d.access_group IN (SELECT value FROM json_each(?)) ORDER BY c.id""",
                (self.embedder.name, self.embedder.dim, _json(groups)),
            ).fetchall()
        ids = [r[0] for r in rows if r[1] is not None]
        flat = np.frombuffer(b"".join(r[1] for r in rows if r[1] is not None), dtype="<f4")
        matrix = flat.reshape(len(ids), self.embedder.dim)
        return _Scope({r[0] for r in rows}, ids, {c: i for i, c in enumerate(ids)}, matrix)

    def _link(self, q: _Query) -> list[LinkedEntity]:
        if q.scope.names is None:
            q.scope.names = NameIndex(self.graph.entities(q.groups))
        return q.scope.names.link(q.text, self.embedder, lambda: q.vector, self.settings.max_seeds)

    # ---------- legs: ranked chunk ids, at most LEG_LIMIT ----------
    def _keyword(self, con: sqlite3.Connection, q: _Query) -> list[str]:
        """FTS5 bm25 uses term statistics of the whole index, including documents this reader cannot see. Only the order
        of visible chunks is used and the scores are never returned, which leaves a weak influence on that order.
        Removing it completely needs one FTS index per scope."""
        if not q.terms:
            return []
        rows = con.execute(
            """SELECT c.id FROM chunks_fts f JOIN chunks c ON c.id = f.chunk_id JOIN documents d ON d.id = c.document_id
               WHERE chunks_fts MATCH ? AND d.access_group IN (SELECT value FROM json_each(?))
               ORDER BY bm25(chunks_fts), c.id LIMIT ?""",
            (fts_query(q.terms), _json(q.groups), LEG_LIMIT),
        )
        return [r[0] for r in rows if r[0] in q.scope.visible]

    def _dense(self, q: _Query) -> list[str]:
        sims = q.similarities
        if len(sims) > LEG_LIMIT:
            top = np.argpartition(-sims, LEG_LIMIT)[:LEG_LIMIT]
        else:
            top = np.arange(len(sims))
        return [q.scope.ids[i] for i in top[np.lexsort((top, -sims[top]))] if sims[i] > 0]

    def _ppr(self, q: _Query, links: list[LinkedEntity], dense: list[str]) -> list[str]:
        """Personalized PageRank from the seeds. Without seeds there is nothing to walk from and the leg stays empty."""
        if not links:
            return []
        graph = self.graph.projection(q.groups)
        # Hub penalty: an entity named in many chunks says little about which chunk matters.
        seeds = {x.entity.id: x.score / max(1, len(graph.entity_chunks(x.entity.id))) for x in links}
        total = sum(seeds.values())
        seeds = {e: w / total for e, w in seeds.items()}
        passages: dict[str, float] = {}
        weight = self.settings.ppr_passage_weight
        if dense and weight > 0:
            sims = np.array([q.similarity(c) for c in dense])
            spread = float(sims.max() - sims.min())
            scaled = (sims - sims.min()) / spread if spread > 0 else np.ones(len(sims))
            known = set(graph.chunk_ids)
            passages = {c: weight * float(s) for c, s in zip(dense, scaled, strict=True) if s > 0 and c in known}
        total = 1 + sum(passages.values())
        _, scores = graph.ppr(
            {e: w / total for e, w in seeds.items()}, {c: w / total for c, w in passages.items()}, self.settings.ppr_damping
        )
        ranked = sorted(((s, c) for c, s in scores.items() if s > 0 and c in q.scope.visible), key=lambda x: (-x[0], x[1]))
        return [c for _, c in ranked[:LEG_LIMIT]]

    def _paths(self, q: _Query, links: list[LinkedEntity], scorer: EdgeScorer) -> list[GraphPath]:
        entities = self.graph.entities(q.groups)
        loaded: dict[str, Assertion] = {}

        def usable(p: Path) -> bool:  # every edge must be backed by evidence this reader can open
            loaded.update(self._with_evidence(q, set(p.edges) - loaded.keys()))
            return all(e in loaded for e in p.edges) and all(n in entities for n in p.nodes)

        found = find_paths(self.graph.projection(q.groups), scorer, links, self.settings.max_hops, usable)
        return [
            GraphPath(
                entity_ids=list(p.nodes), entities=[entities[n].name for n in p.nodes],
                assertions=[loaded[e] for e in p.edges], score=p.score,
            )
            for p in found
        ]  # fmt: skip

    def _path_chunks(self, q: _Query, paths: list[GraphPath]) -> list[str]:
        """The best evidence chunk of every edge comes first, so one well-supported edge cannot crowd out the others."""
        per_edge = [
            sorted({e.chunk_id for e in a.evidence}, key=lambda c: (-q.similarity(c), c)) for p in paths for a in p.assertions
        ]
        return _round_robin(per_edge)

    def _communities(self, q: _Query) -> tuple[list[Community], int]:
        """Rank by meaning, shared words and size together. Size gives breadth when the question ('main themes?') names
        no subject. A community that mostly repeats a chosen one, such as its parent, is skipped."""
        every = [c for c in self.graph.communities(q.groups) if c.entity_ids]
        if not every:
            return [], 0
        texts = [f"{c.title}. {c.summary}" for c in every]
        meaning = self.embedder.embed(texts) @ q.vector
        words = [len(set(q.terms) & {t.norm for t in tokens(t)}) for t in texts]
        score = dict.fromkeys(range(len(every)), 0.0)
        for values in (meaning, words, [len(c.entity_ids) for c in every]):
            ranked = sorted((i for i in score if values[i] > 0), key=lambda i: (-values[i], every[i].id))
            for rank, i in enumerate(ranked, 1):
                score[i] += 1 / (self.settings.rrf_k + rank)
        chosen: list[Community] = []
        for i in sorted(score, key=lambda i: (-score[i], every[i].id)):
            mine = set(every[i].entity_ids)
            if all(len(mine & set(c.entity_ids)) <= 0.5 * min(len(mine), len(c.entity_ids)) for c in chosen):
                chosen.append(every[i])
                if len(chosen) == TOP_COMMUNITIES:
                    break
        return chosen, len(every)

    def _community_chunks(self, con: sqlite3.Connection, q: _Query, communities: list[Community]) -> list[str]:
        ids = [i for c in communities for i in c.evidence_ids]
        rows = con.execute("SELECT id, chunk_id FROM evidence WHERE id IN (SELECT value FROM json_each(?))", (_json(ids),))
        chunk_of = {r[0]: r[1] for r in rows if r[1] in q.scope.visible}
        return _round_robin(
            sorted({chunk_of[i] for i in c.evidence_ids if i in chunk_of}, key=lambda x: (-q.similarity(x), x))
            for c in communities
        )

    # ---------- fusion and evidence ----------
    def _fuse(self, legs: dict[str, list[str]]) -> list[tuple[str, float, dict[str, int]]]:
        scores: dict[str, float] = {}
        sources: dict[str, dict[str, int]] = {}
        for leg, ids in legs.items():
            for rank, chunk_id in enumerate(ids, 1):
                scores[chunk_id] = scores.get(chunk_id, 0.0) + self.weights[leg] / (self.settings.rrf_k + rank)
                sources.setdefault(chunk_id, {})[leg] = rank
        return [(c, scores[c], sources[c]) for c in sorted(scores, key=lambda c: (-scores[c], c))]

    def _load(
        self, con: sqlite3.Connection, q: _Query, fused: list[tuple[str, float, dict[str, int]]], top_k: int
    ) -> tuple[list[ScoredChunk], int]:
        """Best first, skipping copies and near-copies of a chunk that is already in. Returns (chunks, skipped)."""
        # The group is checked again here: access may have changed since the scope was loaded.
        rows = con.execute(
            """SELECT c.*, d.title FROM chunks c JOIN documents d ON d.id = c.document_id
               WHERE c.id IN (SELECT value FROM json_each(?)) AND d.access_group IN (SELECT value FROM json_each(?))""",
            (_json(f[0] for f in fused), _json(q.groups)),
        )
        by_id = {r["id"]: dict(r) for r in rows}
        out: list[ScoredChunk] = []
        hashes: set[str] = set()
        vectors: list[np.ndarray] = []
        skipped = 0
        for chunk_id, score, sources in fused:
            row = by_id.get(chunk_id)
            if row is None:
                continue
            at = q.scope.position.get(chunk_id)
            vector = None if at is None else q.scope.matrix[at]
            if row["sha256"] in hashes or (vector is not None and any(float(v @ vector) > DUPLICATE_COSINE for v in vectors)):
                skipped += 1
                continue
            hashes.add(row["sha256"])
            if vector is not None:
                vectors.append(vector)
            title = row.pop("title")
            out.append(ScoredChunk(chunk=Chunk(**row), document_title=title, score=score, sources=sources))
            if len(out) == top_k:
                break
        return out, skipped

    def _seed_assertions(self, q: _Query, links: list[LinkedEntity], scorer: EdgeScorer) -> list[Assertion]:
        near = self.graph.assertions(q.groups, entity_ids={x.entity.id for x in links}, with_evidence=False)
        scorer.score(near)
        near = [a for a in near if a.id in scorer.relevance]
        near.sort(key=lambda a: (-scorer.relevance[a.id], -a.support, -a.confidence, a.id))
        top = [a.id for a in near[:TOP_ASSERTIONS]]
        loaded = self._with_evidence(q, set(top))
        return [loaded[i] for i in top if i in loaded]

    def _with_evidence(self, q: _Query, ids: set[str]) -> dict[str, Assertion]:
        """Assertions with their visible evidence; one without any is dropped."""
        out = {}
        for a in self.graph.assertions(q.groups, ids=ids) if ids else ():
            evidence = [e for e in a.evidence if e.chunk_id in q.scope.visible]
            if evidence:
                out[a.id] = a.model_copy(update={"evidence": evidence})
        return out


def _json(values: Iterable[str]) -> str:
    return json.dumps(sorted(values))


def _round_robin(lists: Iterable[list[str]]) -> list[str]:
    turns = chain.from_iterable(zip_longest(*lists))
    return list(dict.fromkeys(c for c in turns if c is not None))[:LEG_LIMIT]
