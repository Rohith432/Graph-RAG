"""In-memory graph of one permission scope, for traversal and Personalized PageRank."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Iterable, Sequence
from math import log1p

import numpy as np
from scipy import sparse

TOLERANCE = 1e-8
MAX_ITERATIONS = 1000


class Projection:
    """Read-only. Nodes are entity ids and chunk ids. Mention edges only rank; they are not relationships."""

    def __init__(
        self,
        entity_ids: Sequence[str],
        chunk_ids: Sequence[str],
        relations: Iterable[tuple[str, str, str, int]],  # (assertion id, subject id, object id, support), positive only
        mentions: Iterable[tuple[str, str]],  # (entity id, chunk id)
    ):
        self.entity_ids = list(entity_ids)
        self.chunk_ids = list(chunk_ids)
        self._entity_index = {e: i for i, e in enumerate(self.entity_ids)}
        self._chunk_index = {c: i + len(self.entity_ids) for i, c in enumerate(self.chunk_ids)}
        self._neighbors: dict[str, list[tuple[str, str]]] = defaultdict(list)
        self._entity_chunks: dict[str, list[str]] = defaultdict(list)
        related, mentioned = [], []
        for assertion, s, o, support in relations:
            self._neighbors[s].append((o, assertion))
            self._neighbors[o].append((s, assertion))
            related.append((self._entity_index[s], self._entity_index[o], log1p(support)))
        for e, c in sorted(set(mentions)):
            self._entity_chunks[e].append(c)
            mentioned.append((self._entity_index[e], self._chunk_index[c], 1.0))
        for edges in self._neighbors.values():
            edges.sort()
        self._full = self._transition(related + mentioned)
        self._mentions_only = self._transition(mentioned)

    def _transition(self, edges: list[tuple[int, int, float]]) -> tuple[sparse.csr_array, np.ndarray]:
        """Column-stochastic matrix of the undirected graph, and the mask of nodes with no edge."""
        n = len(self.entity_ids) + len(self.chunk_ids)
        rows, cols, weights = np.array(edges, dtype=np.float64).reshape(-1, 3).T
        rows, cols = rows.astype(np.int64), cols.astype(np.int64)
        adjacency = sparse.csr_array(
            (np.concatenate([weights, weights]), (np.concatenate([rows, cols]), np.concatenate([cols, rows]))), shape=(n, n)
        )
        totals = np.asarray(adjacency.sum(axis=0)).ravel()
        dangling = totals == 0
        scale = np.divide(1.0, totals, out=np.zeros(n), where=~dangling)
        return sparse.csr_array(adjacency @ sparse.diags_array(scale)), dangling

    def neighbors(self, entity_id: str) -> list[tuple[str, str]]:
        return list(self._neighbors.get(entity_id, ()))

    def entity_chunks(self, entity_id: str) -> list[str]:
        return list(self._entity_chunks.get(entity_id, ()))

    def degree(self, entity_id: str) -> int:
        """Number of relationships, not of distinct neighbours."""
        return len(self._neighbors.get(entity_id, ()))

    def ppr(
        self,
        entity_reset: dict[str, float],
        chunk_reset: dict[str, float],
        damping: float,
        include_relations: bool = True,
    ) -> tuple[dict[str, float], dict[str, float]]:
        """`damping` is the probability of following an edge. A walker on a node without edges jumps back to the seeds."""
        if not 0 <= damping < 1:
            raise ValueError("damping must be in [0, 1)")
        reset = np.zeros(len(self.entity_ids) + len(self.chunk_ids))
        for index, seeds in ((self._entity_index, entity_reset), (self._chunk_index, chunk_reset)):
            for node, weight in seeds.items():
                if node in index and weight > 0:
                    reset[index[node]] = weight
        if not reset.any():
            return {}, {}
        reset /= reset.sum()
        matrix, dangling = self._full if include_relations else self._mentions_only
        x = reset
        for _ in range(MAX_ITERATIONS):
            new = damping * (matrix @ x + x[dangling].sum() * reset) + (1 - damping) * reset
            done = np.abs(new - x).sum() < TOLERANCE
            x = new
            if done:
                break
        n = len(self.entity_ids)
        return (
            {self.entity_ids[i]: float(x[i]) for i in np.flatnonzero(x[:n])},
            {self.chunk_ids[i]: float(x[n + i]) for i in np.flatnonzero(x[n:])},
        )
