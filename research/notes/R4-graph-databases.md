# R4: Graph stores, vector options, graph libraries (as of 2027-01-01)

Evidence: [P] primary-read, [S] secondary, [U] unverified, [M] measured here.

## Recommendation
**SQLite (stdlib) as the system of record**: node, edge, chunk and provenance tables, indexes on both edge directions and on document, WAL, FTS5. Build an **in-memory graph projection** (igraph or NetworkX) for algorithms. Run communities with **graspologic-native** `hierarchical_leiden` (MIT classifier, installed and ran on Python 3.13 [M]).

**Fallback: LadybugDB (`ladybug` on PyPI, pinned)** if Cypher or variable-length path queries become a product need. Put storage behind a small repository interface so the swap stays local.

Why: SQLite was fast enough at test scale, adds no dependency, carries no vendor or fork risk, and holds provenance naturally. Cost: traversal is hand-written SQL, and the projection must be rebuilt or patched after writes.

## Micro-benchmark [M]
20k nodes, 80k edges, 100 "documents"; 2 CPUs; median of 3 runs; 200 seeds; mean 2-hop result 66.8 nodes. All eight returned identical 2-hop sets. Script: `experiments/graph_store_microbench.py`, raw: `.json`.

| Store (version) | Load s | Disk MB | 2-hop p50 / p95 ms | +1k edges ms | Delete doc ms | Peak RSS MB |
|---|---|---|---|---|---|---|
| SQLite 3.55.0 | 0.16 | 16.9 | 0.060 / 0.098 | 11 | 13 | 72 |
| ladybug 0.24.1 | 0.54 | 23.9 | 0.58 / 0.76 | 86 | 20 | 229 |
| kuzu 0.11.3 | 0.43 | 26.2 | 2.59 / 2.86 | 415 | 25 | 242 |
| real_ladybug 0.15.3 | 0.52 | 24.4 | 2.68 / 2.95 | 381 | 25 | 269 |
| falkordblite 1.0.0 | 1.33 | 7.4 | 0.14 / 0.21 | 17 | 37 | 74* |
| DuckDB 2.0.1 | 0.29 | 10.5 | 2.88 / 4.08 | 433 | 7.7 | 161 |
| NetworkX 3.7 (memory) | 0.32 | 15.1 (pickle) | 0.024 / 0.044 | 2.4 | 68 | 131 |
| igraph 1.0.0 (memory) | 0.10 | 12.6 (pickle) | 0.013 / 0.019 | 4.9 | 18 | 104 |

\*Python process only; the database server subprocess is not counted.

Reading limits:
- Small, warm, single-client, 2 hops only. Nothing here predicts behaviour at millions of edges or deeper traversals.
- Load paths and durability differ per store (see JSON notes), so load, insert and delete are indicative. SQL inserts did no endpoint lookup; Cypher/Falkor inserts matched both endpoints.
- Query form matters: kuzu and real_ladybug took about 13 ms p50 when the same 2-hop query was written as fixed-length joins; ladybug took 0.51 ms.
- Peak RSS includes the benchmark's input data in each process.

## Kuzu and its forks
- `kuzudb/kuzu` was archived on 10 Oct 2025; last release 0.11.3; MIT [P]. It still installs and runs on 3.13 [M]. Do not start new work on it.
- LadybugDB is the active continuation found: PyPI `ladybug` 0.24.1 (23 Dec 2026), dev builds to 31 Dec, MIT [P].
- **`real_ladybug` is the old package name**: last release 0.15.3, 1 Apr 2026 [P]. Do not use it. Here its relationship `count(*)` overcounted after a delete until `CHECKPOINT` (79,496 vs 79,167); row scans were correct [M]. ladybug 0.24.1 and kuzu did not show this.
- A Kuzu 0.11.3 database file does not open in ladybug 0.24.1 or real_ladybug ("not a valid Lbug database file") [M]; plan export/import.
- Importing real_ladybug after kuzu in one process raised a type-registration ImportError and segfaulted [M].
- Bighorn (Kineviz) is a fork whose README still mostly carries the upstream archive notice; its maintenance state is [U]. RyuGraph, another fork, appeared in search only [U].
- Ladybug risk: fast-moving 0.x releases, with storage-version changes in release notes [P]. Pin and keep rebuild-from-source-data possible.

## Server and other graph stores (not benchmarked)
| Store | Licence | Fit here |
|---|---|---|
| Neo4j Community | GPLv3 [P] | Richest ecosystem [U]; separate JVM server; Docker route untestable here. |
| Memgraph | BSL (Community), MEL (Enterprise) [P] | In-memory, ACID server [P, vendor claim]; RAM-bound. |
| ArangoDB | BSL 1.1 source, production use restricted for hosted database offerings [P] | Multi-model server. Binary Community licence and dataset cap [U]. |
| FalkorDB | SSPLv1 [P] | Redis module using GraphBLAS matrices [P]. Speed claims on its site are **vendor claims**; not used. |
| falkordblite | Wrapper BSD; wheel metadata also lists SSPL/AGPL parts [P] | Python >=3.12; spawns a bundled valkey-server on a Unix socket, no TCP port [M]. Manylinux_2_34 and macOS wheels [P]. |

No independent cross-database benchmark was reviewed.

## Concurrency and operations
- Ladybug: one read-write Database object per file, or several read-only processes; multi-process writing needs a server in front. Threads may share one database through separate connections; ACID transactions [P, project docs].
- SQLite: single writer, concurrent readers under WAL [U, general knowledge]; same process model suits a local app with one ingestion worker.
- DuckDB: analytics engine; in this test small incremental inserts were slow (433 ms per 1k) [M]. Not preferred as the graph store.
- NetworkX/igraph: no persistence or transactions of their own.

## Vector options (brief; none benchmarked)
- Start with embeddings in SQLite and exact NumPy search; add an index only after measuring a need [U, design judgement].
- FAISS (`faiss-cpu` 1.16.1, MIT [P]): index library; you manage ids, metadata, deletes.
- Qdrant (client 1.21.0, Apache-2.0 [P]): best if a filtering vector server is wanted; client local mode is for small data [U].
- pgvector (client 0.5.1, MIT [P]): sensible only if Postgres is already present.
- Chroma (1.5.9, Apache [P]): convenient, adds a second store to keep consistent.

## Graph processing
- NetworkX 3.7, BSD-3 [P]: easiest API. It has `leiden_communities`, but the default metric is CPM: on the 34-node karate graph it returned 18 communities (weighted) [M]. Set `metric` deliberately.
- igraph 1.0.0 (GPL) and leidenalg 0.12.0 (GPL-3.0-or-later) [P]: fast and mature, but copyleft matters for a public repo that depends on them. Decide the project licence first.
- graspologic 3.4.4 requires Python <3.13 [P], so it will not install here. Use `graspologic-native` 1.3.1 directly; it needs numpy and scipy [P].

## Contradictions and uncertainties
- Search snippets and older posts may name `real_ladybug`; PyPI shows `ladybug` is current.
- The Ladybug releases page copy available showed 0.21.2 as latest (Oct 2026); PyPI is newer and was used.
- FalkorDB's README calls the repository a Rust implementation; whether the bundled module in falkordblite 1.0.0 is that code was not checked.
- SQLite versus ladybug ranking could reverse for long variable-length traversals: not measured.
