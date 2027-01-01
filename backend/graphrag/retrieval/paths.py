"""Explicit multi-hop paths: beam search over asserted relationships, scored against the question."""

from __future__ import annotations

from collections.abc import Callable
from itertools import combinations
from math import exp, log, log2
from typing import NamedTuple

import numpy as np

from ..interfaces import Embedder, GraphStore, Projection
from ..models import Assertion, LinkedEntity
from .text import tokens

BEAM = 50
TOP_PATHS = 5
MAX_NEW_EDGES = 200  # edges embedded per step; a hub can have thousands
MIN_RELEVANCE = 0.01  # keeps the geometric mean defined when cosine <= 0


def edge_text(a: Assertion) -> str:
    relation = a.raw_predicate if a.relation == "OTHER" else a.relation.replace("_", " ").lower()
    return f"{a.subject} {relation} {a.object}"


class EdgeScorer:
    """Relevance of assertions to one question, in (0, 1]. Each edge is fetched and embedded once per question."""

    def __init__(self, graph: GraphStore, groups: frozenset[str], embedder: Embedder, vector: np.ndarray, terms: list[str]):
        self.graph, self.groups, self.embedder, self.vector, self.terms = graph, groups, embedder, vector, set(terms)
        self.relevance: dict[str, float] = {}
        self.dropped = 0

    def score_ids(self, ids: set[str]) -> None:
        new = ids - self.relevance.keys()
        if new:
            self.score(self.graph.assertions(self.groups, ids=new, with_evidence=False))

    def score(self, assertions: list[Assertion]) -> None:
        new = [(edge_text(a), a) for a in assertions if a.id not in self.relevance]
        if len(new) > MAX_NEW_EDGES:
            new.sort(key=lambda x: (-len(self.terms & {t.norm for t in tokens(x[0])}), -x[1].confidence, x[1].id))
            self.dropped += len(new) - MAX_NEW_EDGES
            new = new[:MAX_NEW_EDGES]
        if new:
            sims = self.embedder.embed([text for text, _ in new]) @ self.vector
            for (_, a), sim in zip(new, sims, strict=True):
                self.relevance[a.id] = min(1.0, max(MIN_RELEVANCE, float(sim)))


class Path(NamedTuple):
    nodes: tuple[str, ...]
    edges: tuple[str, ...]  # assertion ids
    log_relevance: float  # sum over edges
    penalty: float  # product over intermediate nodes

    @property
    def score(self) -> float:
        return exp(self.log_relevance / len(self.edges)) * self.penalty


def _distances(graph: Projection, target: str, limit: int) -> dict[str, int]:
    dist, frontier = {target: 0}, [target]
    for d in range(1, limit + 1):
        frontier = list(dict.fromkeys(o for n in frontier for o, _ in graph.neighbors(n) if o not in dist))
        dist.update(dict.fromkeys(frontier, d))
    return dist


def _search(graph: Projection, scorer: EdgeScorer, start: str, max_hops: int, target: str | None = None) -> list[Path]:
    # Knowing the distance to the target stops the beam from filling with branches that can never reach it.
    dist = _distances(graph, target, max_hops - 1) if target else {}
    beam, done = [Path((start,), (), 0.0, 1.0)], []
    for depth in range(1, max_hops + 1):
        steps = []
        for p in beam:
            tail = p.nodes[-1]
            penalty = p.penalty if depth == 1 else p.penalty / log2(2 + graph.degree(tail))
            for other, edge in graph.neighbors(tail):
                if other not in p.nodes and (target is None or dist.get(other, max_hops) <= max_hops - depth):
                    steps.append((p, penalty, other, edge))
        scorer.score_ids({s[3] for s in steps})
        best: dict[tuple[str, ...], Path] = {}  # parallel edges: keep the most relevant one per node sequence
        for p, penalty, other, edge in steps:
            if edge in scorer.relevance:
                new = Path((*p.nodes, other), (*p.edges, edge), p.log_relevance + log(scorer.relevance[edge]), penalty)
                if new.nodes not in best or new.score > best[new.nodes].score:
                    best[new.nodes] = new
        ranked = sorted(best.values(), key=_order)
        done += [p for p in ranked if target is None or p.nodes[-1] == target]
        beam = [p for p in ranked if p.nodes[-1] != target][:BEAM]
    return done


def _order(p: Path) -> tuple:
    return (-p.score, len(p.edges), p.nodes)


def find_paths(
    graph: Projection, scorer: EdgeScorer, links: list[LinkedEntity], max_hops: int, usable: Callable[[Path], bool]
) -> list[Path]:
    """Paths between differently named seeds; without any, paths leading outward from each seed."""
    found = [
        p
        for a, b in combinations(links, 2)
        if a.matched_text.casefold() != b.matched_text.casefold()  # not two readings of one ambiguous name
        for p in _search(graph, scorer, a.entity.id, max_hops, b.entity.id)
    ]
    if not found:
        found = [p for x in links for p in _search(graph, scorer, x.entity.id, max_hops)]
        # Single edges always outscore longer paths (no hub penalty) and are already listed as local assertions.
        found = [p for p in found if len(p.edges) > 1] or found
    out = []
    for p in sorted(found, key=_order):
        if usable(p):
            out.append(p)
            if len(out) == TOP_PATHS:
                break
    return out
