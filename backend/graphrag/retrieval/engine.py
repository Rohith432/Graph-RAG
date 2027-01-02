"""Hybrid retrieval: keyword, vector and graph legs fused by reciprocal rank, plus paths and communities.

The first HEAD keyword+vector hits are treated as the first hop. They keep their places, and the graph legs compete for the
places below them: graph evidence is there to add what the question's own words cannot find, not to reorder what they found."""

from __future__ import annotations

import json
import re
import sqlite3
import threading
from collections import OrderedDict
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from functools import cached_property
from itertools import chain, zip_longest
from math import log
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
    Intent,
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
from .text import asks_for_several, content_terms, fts_query, normalise, term_coverage, tokens

LEG_LIMIT = 50
HEAD = 2  # 2, 3 and 4 behave alike (experiments/retrieval_tuning.json); 2 leaves the most room for second-hop evidence
BRIDGE_LIMIT = 10
TOP_ASSERTIONS = 10
TOP_COMMUNITIES = 8
DUPLICATE_COSINE = 0.95
MAX_SCOPES = 4  # matrices kept in memory
MAX_SIDES = 4  # things compared in one question
LIST_DOCUMENTS = 6  # documents whose tables and lists are added to a question for a list
MAX_COMPANIONS = 24

LEGS = {
    "keyword": ("keyword",),
    "vector": ("vector",),
    "hybrid": ("keyword", "vector"),
    "local": ("keyword", "vector", "graph", "bridge"),
    "multi_hop": ("keyword", "vector", "graph", "bridge", "path"),
    "global": ("keyword", "vector", "community"),
}
# PageRank knows what is near the first hop but not what was asked, so it counts half.
LEG_WEIGHTS = {"keyword": 1.0, "vector": 1.0, "graph": 0.5, "bridge": 1.0, "path": 1.0, "community": 1.0, "reworded": 0.5}
LINKED_MODES = ("auto", "local", "multi_hop", "global")


@dataclass
class _Scope:
    """What one set of groups can see at one index version."""

    visible: set[str]  # chunk ids
    ids: list[str]  # chunks that have a vector, in matrix order
    position: dict[str, int]
    matrix: np.ndarray
    names: NameIndex | None = None
    chunk_entities: dict[str, list[str]] | None = None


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
        """leg_weights overrides the RRF weight per leg (default LEG_WEIGHTS); 0 switches the leg off. For damping, passage weight,
        seeds and hops pass a changed copy of Settings."""
        unknown = set(leg_weights or ()) - set(LEG_WEIGHTS)
        if unknown:
            raise ValueError(f"unknown legs: {sorted(unknown)}")
        self.settings, self.db, self.graph, self.embedder, self.cache = settings, db, graph, embedder, cache
        self.weights = LEG_WEIGHTS | dict(leg_weights or {})
        self._scopes: OrderedDict[tuple[int, frozenset[str]], _Scope] = OrderedDict()
        self._lock = threading.Lock()

    def retrieve(
        self, question: str, principal: Principal, mode: str = "auto", top_k: int | None = None, use_cache: bool = True,
        intent: Intent | None = None, owner: str = "", alternatives: Sequence[str] = (),
    ) -> RetrievalResult:  # fmt: skip
        """`intent` is used in 'auto' mode only. With an `owner` the saved copy is theirs alone and goes with their conversations."""
        if mode not in get_args(Mode):
            raise ValueError(f"unknown retrieval mode: {mode}")
        top_k = max(1, min(top_k or self.settings.top_k, LEG_LIMIT))
        text = normalise(question)
        start = perf_counter()
        version = self.db.index_version()
        intent = intent if mode == "auto" else None
        key = self._cache_key(text, principal, mode, top_k, version)
        if intent:
            key |= {"route": intent.route, "routed_by": intent.source, "comparison": intent.comparison}
        others = [] if mode == "keyword" else [normalise(a) for a in alternatives]
        if others:
            key["alternatives"] = others
        if owner:
            key["owner"] = owner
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
        result = self._run(text, principal.groups, mode, top_k, version, intent, others)
        result.alternatives = others
        if mode == "auto" and ((intent and intent.route == "list") or asks_for_several(text)):
            result = self._with_lists(result, principal.groups)
        if intent and intent.comparison:
            result = self._both_sides(result, principal.groups, top_k, version)
        # A commit during the run may have mixed two index versions; such a result is not stored.
        if use_cache and self.db.index_version() == version:
            value = result.model_dump(mode="json")
            self.cache.put(
                "retrieval",
                key,
                value,
                scope=principal.scope_key,
                deps=self._dependencies(result) | ({f"user:{owner}"} if owner else set()),
            )
        return result

    def _cache_key(self, text: str, principal: Principal, mode: str, top_k: int, version: int) -> dict[str, Any]:
        s = self.settings
        return {
            "question": text, "mode": mode, "top_k": top_k, "index_version": version, "embedder": self.embedder.name,
            "weights": self.weights, "head": HEAD, "rrf_k": s.rrf_k, "damping": s.ppr_damping, "passage_weight": s.ppr_passage_weight,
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

    # ---------- lists ----------
    def _with_lists(self, result: RetrievalResult, groups: frozenset[str]) -> RetrievalResult:
        """A list is useless in part. After the ranked passages come, out of rank, the tables and list passages of the best documents
        and of those whose title the question names. `top_k` therefore does not bound the passages of such a question."""
        start = perf_counter()
        words = set(content_terms(result.question))
        best = list(dict.fromkeys(c.chunk.document_id for c in result.chunks))[:LIST_DOCUMENTS]
        with self.db.connect() as con:
            visible = "access_group IN (SELECT value FROM json_each(?))"
            titles = con.execute(f"SELECT id, title FROM documents WHERE {visible} ORDER BY id", (_json(groups),)).fetchall()
            shared = {r["id"]: len(words & set(content_terms(r["title"]))) for r in titles}
            named = sorted((d for d in shared if shared[d] >= 2 and d not in best), key=lambda d: (-shared[d], d))
            documents = [*named[:2], *best]
            rows = con.execute(
                f"""SELECT c.*, d.title FROM chunks c JOIN documents d ON d.id = c.document_id
                   WHERE c.document_id IN (SELECT value FROM json_each(?)) AND d.{visible}
                   AND (c.kind IN ('table', 'list') OR d.id IN (SELECT value FROM json_each(?)))""",
                (_json(documents), _json(groups), _json(d for d in documents[:3])),
            ).fetchall()
        have = {c.chunk.id for c in result.chunks}
        hashes = {c.chunk.sha256 for c in result.chunks}
        order = {d: n for n, d in enumerate(documents)}
        rows = sorted((r for r in rows if r["id"] not in have), key=lambda r: (order[r["document_id"]], r["ordinal"]))
        added = []
        for row in map(dict, rows):
            title = row.pop("title")
            if row["sha256"] not in hashes and len(added) < MAX_COMPANIONS:
                hashes.add(row["sha256"])
                added.append(ScoredChunk(chunk=Chunk(**row), document_title=title, score=0.0, sources={}))
        detail = {"documents": len(documents), "chunks": [c.chunk.id for c in added]}
        step = TraceStep(stage="lists", ms=(perf_counter() - start) * 1000, detail=detail)
        return result.model_copy(update={"chunks": [*result.chunks, *added], "trace": [*result.trace, step]})

    # ---------- one retrieval ----------
    def _both_sides(self, whole: RetrievalResult, groups: frozenset[str], top_k: int, version: int) -> RetrievalResult:
        """A comparison is searched once more for each thing it names, so that the better documented one does not fill every place."""
        names = list(dict.fromkeys(x.matched_text for x in whole.entities if x.method != "embedding"))[:MAX_SIDES]
        if len({n.casefold() for n in names}) < 2:
            return whole
        start = perf_counter()
        runs = []
        for name in names:
            others = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True) if n != name)
            runs.append(self._run(re.sub(rf"(?<!\w)(?:{others})(?!\w)", " ", whole.question), groups, "local", top_k, version))
        runs.append(whole)
        by_id = {c.chunk.id: c for run in reversed(runs) for c in run.chunks}
        scores = dict.fromkeys(by_id, 0.0)
        for run in runs:
            for rank, c in enumerate(run.chunks, 1):
                scores[c.chunk.id] += 1 / (self.settings.rrf_k + rank)
        best = sorted(by_id, key=lambda i: (-scores[i], i))[:top_k]
        chunks = [by_id[i].model_copy(update={"score": scores[i]}) for i in best]
        facts = chain.from_iterable(zip_longest(*(run.assertions for run in runs)))
        detail = {"sides": len(names), "chunks": best}
        return whole.model_copy(
            update={
                "chunks": chunks,
                "assertions": list({a.id: a for a in facts if a}.values()),
                "term_coverage": term_coverage(content_terms(whole.question), [c.chunk.text for c in chunks]),
                "trace": [*whole.trace, TraceStep(stage="comparison", ms=(perf_counter() - start) * 1000, detail=detail)],
            }
        )

    def _run(
        self, text: str, groups: frozenset[str], mode: str, top_k: int, version: int, intent: Intent | None = None,
        alternatives: Sequence[str] = (),
    ) -> RetrievalResult:  # fmt: skip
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
            mode, d["reason"] = route(text, links, intent) if mode == "auto" else (mode, "requested")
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
            head = [f[0] for f in self._fuse(legs)[:HEAD]]
            if alternatives and self.weights["reworded"] > 0:
                with trace.step("reworded") as d:
                    legs["reworded"] = self._reworded(con, alternatives, scope, groups)
                    d.update(questions=len(alternatives), hits=len(legs["reworded"]))
            if "graph" in on:
                with trace.step("graph_ppr") as d:
                    legs["graph"] = self._ppr(q, links, head)
                    d.update(seeds=len(links), hits=len(legs["graph"]))
            if "bridge" in on:
                with trace.step("bridge") as d:
                    legs["bridge"] = self._bridge(con, q, links, head)
                    d.update(sources=len(head), hits=len(legs["bridge"]))
            scorer = None
            if mode in ("local", "multi_hop") and links:
                scorer = EdgeScorer(self.graph, groups, self.embedder, q.vector, q.terms)
            if "path" in on:
                with trace.step("paths") as d:
                    result.paths = self._paths(q, links, scorer) if scorer else []
                    legs["path"] = self._path_chunks(q, links, result.paths)
                    d.update(paths=[[a.id for a in p.assertions] for p in result.paths], hits=len(legs["path"]))
                    d["edges_skipped"] = scorer.dropped if scorer else 0
            if "community" in on:
                with trace.step("communities") as d:
                    result.communities, considered = self._communities(q)
                    legs["community"] = self._community_chunks(con, q, result.communities)
                    d.update(considered=considered, chosen=[c.id for c in result.communities], hits=len(legs["community"]))
            with trace.step("fusion") as d:
                fused = self._keep_head(head, self._fuse(legs))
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

    def _reworded(self, con: sqlite3.Connection, texts: Sequence[str], scope: _Scope, groups: frozenset[str]) -> list[str]:
        """Other wordings of the question, fused among themselves into one leg: however many there are, the asked words weigh more."""
        scores: dict[str, float] = {}
        for text in texts:
            q = _Query(text, self.embedder, scope, groups)
            for ids in (self._keyword(con, q), self._dense(q)):
                for rank, chunk in enumerate(ids, 1):
                    scores[chunk] = scores.get(chunk, 0.0) + 1 / (self.settings.rrf_k + rank)
        return sorted(scores, key=lambda c: (-scores[c], c))[:LEG_LIMIT]

    def _ppr(self, q: _Query, links: list[LinkedEntity], head: list[str]) -> list[str]:
        """Personalized PageRank from the linked entities and the first-hop chunks. ppr_passage_weight is the weight of all
        those chunks together, where the entities together have 1."""
        graph = self.graph.projection(q.groups)
        # Hub penalty: an entity named in many chunks says little about which chunk matters.
        seeds = {x.entity.id: x.score / max(1, len(graph.entity_chunks(x.entity.id))) for x in links}
        known = set(graph.chunk_ids)
        passages = {c: 1 / rank for rank, c in enumerate(head, 1) if c in known}
        parts = [(seeds, 1.0), (passages, self.settings.ppr_passage_weight)]
        whole = sum(weight for part, weight in parts if part)
        if not whole:
            return []
        entity_reset, chunk_reset = (
            {k: v * weight / whole / sum(part.values()) for k, v in part.items()} if weight else {} for part, weight in parts
        )
        _, scores = graph.ppr(entity_reset, chunk_reset, self.settings.ppr_damping)
        ranked = sorted(((s, c) for c, s in scores.items() if s > 0 and c in q.scope.visible), key=lambda x: (-x[0], x[1]))
        return [c for _, c in ranked[:LEG_LIMIT]]

    def _bridge(self, con: sqlite3.Connection, q: _Query, links: list[LinkedEntity], head: list[str]) -> list[str]:
        """Second hop: from a first-hop chunk, over an entity it mentions, to a chunk that has what the first one lacks.

        "Who runs the company that makes X?" finds a chunk about X, which names the company but not who runs it. Among the
        other chunks that mention the company, the one with the missing words is the likely second hop. Score = share of
        the missing question words it holds, rare words counting more, times the rarity of the entity. An entity that the
        question names is no bridge: the keyword leg already searched for it."""
        graph, total = self.graph.projection(q.groups), len(q.scope.visible)
        if q.scope.chunk_entities is None:
            mentions: dict[str, list[str]] = {}
            for e in graph.entity_ids:
                for c in graph.entity_chunks(e):
                    mentions.setdefault(c, []).append(e)
            q.scope.chunk_entities = mentions
        sql = "SELECT chunk_id FROM chunks_fts WHERE chunks_fts MATCH ?"
        # Counted over visible chunks only, so that hidden documents cannot influence the weights.
        holders = [{r[0] for r in con.execute(sql, (fts_query([t]),))} & q.scope.visible for t in q.terms]
        words = [(h, log(1 + total / len(h))) for h in holders if h]
        named = {x.entity.id for x in links}
        scores: dict[str, float] = {}
        for source in head:
            missing = [(h, w) for h, w in words if source not in h]
            most = sum(w for _, w in missing)
            for e in q.scope.chunk_entities.get(source, ()):
                if e in named:
                    continue
                targets = graph.entity_chunks(e)
                if not targets:  # deleted by a commit after this scope was loaded
                    continue
                rarity = log(1 + total / len(targets)) / log(1 + total)
                for c in targets:
                    score = sum(w for h, w in missing if c in h) / most * rarity if most and c not in head else 0
                    if score > scores.get(c, 0):
                        scores[c] = score
        return sorted(scores, key=lambda c: (-scores[c], -q.similarity(c), c))[:BRIDGE_LIMIT]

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

    def _path_chunks(self, q: _Query, links: list[LinkedEntity], paths: list[GraphPath]) -> list[str]:
        """Evidence of paths that join two entities of the question. A path that leads outward from one entity is a guess
        about what was asked, so it is shown but does not rank chunks. The best evidence chunk of every edge comes first,
        so one well-supported edge cannot crowd out the others."""
        named = {x.entity.id for x in links}
        per_edge = [
            sorted({e.chunk_id for e in a.evidence}, key=lambda c: (-q.similarity(c), c))
            for p in paths
            if {p.entity_ids[0], p.entity_ids[-1]} <= named
            for a in p.assertions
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

    @staticmethod
    def _keep_head(head: list[str], fused: list[tuple[str, float, dict[str, int]]]) -> list[tuple[str, float, dict[str, int]]]:
        """First-hop hits stay in front. Their scores are raised where needed, so that the order and the scores agree."""
        by_id = {f[0]: f for f in fused}
        out = [by_id[c] for c in head] + [f for f in fused if f[0] not in head]
        for i in range(min(len(head), len(out) - 1) - 1, -1, -1):
            out[i] = (out[i][0], max(out[i][1], out[i + 1][1]), out[i][2])
        return out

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
