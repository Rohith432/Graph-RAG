# Caching strategy

Code: `backend/graphrag/cache/store.py` (`SqliteCache`) and `backend/graphrag/embeddings/`. Research: `research/notes/R6-caching-tokens.md`.

## How the local cache works

- **Exact match only.** Key = SHA-256 of canonical JSON of `[stage, STAGE_VERSIONS[stage], scope, key]`. Never put an API key in `key`.
- **Storage.** `data/cache.db`, separate from the main database, WAL, mode 0600, `secure_delete` on. Values are JSON, zlib-compressed above 4 KB; vectors are raw float32. No pickle.
- **Memory.** A byte-bounded LRU (32 MB by default) holds immutable text or bytes; every JSON read returns a new object and vectors are read-only. It is dropped when another connection writes to the file.
- **Computing once.** `get_or_compute` locks per key, so concurrent identical requests in one process compute once. Separate processes can still compute twice. Exceptions are not cached. A result computed while this instance ran `invalidate` or `clear` is returned but not stored.
- **Limits.** `cleanup()` removes expired entries, then least recently used ones down to 90% of `cache_max_mb`. It also runs every 200 writes, or after writes totalling 10% of the limit. The limit counts stored values, not indexes or the WAL. Entries above 90% of the limit are not stored.
- **Bumping a version** in `STAGE_VERSIONS` makes a stage's old entries unreachable; LRU eviction or `clear(stage)` reclaims them.
- **Disabled** (`cache_enabled=false`): every call computes and counts a miss.
- **Stats** are persisted per stage: hits, misses, hit rate, entries, bytes, `saved_ms` (the original compute time of each hit) and `avoided_llm_calls` (hits in an LLM stage whose value has top-level `"_llm": true`). Hit counters and `last_used` are written in batches, so a crash can lose the last few.

## The eight layers

The cache provides the mechanism; each caller builds its key and passes `scope`, `deps` and `ttl`. **In code** today: parse and embedding. The other rows are the **requirement** for the module that owns the stage.

| Layer (stage) | Key | Invalidated by | Scope / isolation | TTL |
|---|---|---|---|---|
| 1 Parse (`parse`), in code | file SHA-256, parser kind and version, ingestion limits, extension | new bytes, version or limits; `sha:<hash>` dependency | shared (content-addressed) | none |
| 2 Entities (`entities`) | chunk SHA-256, extractor fingerprint (model, prompt hash, schema, ontology version, sampling) | any key change | shared; use a corpus namespace if corpora must not share | none |
| 3 Relations (`relations`) | as entities, plus a hash of the input entities | any key change | as entities | none |
| 4 Embedding (`embedding`), in code | model name, version and dimension; text SHA-256 | model or version change; LRU | shared | none |
| 5 Graph resolution (`graph_resolution`) | hashes of both records, rules version (and model if an LLM decides) | either record or the rules change | scope = access groups if records come from scoped documents | none |
| 6 Community summary (`community_summary`) | sorted content hashes of member entities and edges, model, prompt hash | any member change; `doc:<id>` | **scope = sorted access groups** | none |
| 7 Retrieval (`retrieval`) | normalised question, mode, filters, top-k, `index_version`, embedder name | `index_version` bump; `doc:<id>` | **scope = sorted access groups** | session |
| 8a Answer (`answer`) | question, history hash, context hash, provider, exact model, prompt hash, params | any key change; `doc:<id>` | **scope = sorted access groups** | `answer_ttl_s` (24 h) |

Normalise whitespace and Unicode only, never meaning. The graph itself is not cached here: it is re-derived from stored raw extractions (D4).

### Isolation and deletion

- Scope is part of the key, so one scope cannot read another's entry. A caller that omits it on layers 6-8a shares results across readers.
- Content-addressed layers are shared: a reader needs the same input bytes to reach an entry, but hit timing can reveal that identical content was processed before.
- Deleting a document does not by itself erase cached content. The caller must `invalidate("doc:<id>")` and `invalidate("sha:<file hash>")`, which only reaches entries that declared those dependencies. Vectors have no dependencies: they age out by LRU, or use `clear("embedding")`.

### 8b Provider prompt cache

This is the provider's cache, not ours, and is a rule for the LLM layer; its savings and hit rate here are **not measured**.

- Matching is on an exact prefix: stable instructions, ontology, schema and examples first; chunk or question last; no timestamps or unsorted JSON in the prefix.
- Send one request before fanning out, so later ones can find the entry (unverified behaviour).
- Prompts below a provider's minimum length do not cache. Do not pad them without measuring.
- Record cached and cache-write tokens in the usage ledger. Providers count them differently: Anthropic's `input_tokens` excludes them.
- Leave OpenRouter's response cache off. Minimums, TTLs and prices are in R6 section 1.

## Backend comparison

Only the CVE comes from a source R6 read directly; the other traits are general knowledge, not tested here.

| Backend | For | Against | Verdict |
|---|---|---|---|
| In-memory LRU | simplest | lost on restart | front layer only |
| SQLite (WAL) | standard library, transactions, dependency queries | one writer; eviction is ours | **chosen** |
| Redis | built-in TTL and eviction | another server to run and secure | no measured need |
| diskcache | ready-made eviction | pickle by default; CVE-2025-69872 (through 5.6.3) allows code execution by anyone who can write its directory | rejected |

## Why there is no semantic cache

A semantic cache answers a *similar* question with a stored answer. The vCache authors report that similarity scores of correct and incorrect hits overlap and that no single threshold works well (their results, partly read; not reproduced here). Likely false hits in this app are negation, a swapped entity, a changed date or number, a reversed relation, a follow-up without its history, and a stale index. A wrong cited answer costs more than a miss.

## Measured latencies

Measured on the shared 2-CPU build machine, one thread, warm OS file cache, synthetic data. Indicative only.

| `get` hit | memory p50 / p95 | SQLite p50 / p95 |
|---|---|---|
| about 1 KB JSON | 0.007 / 0.009 ms | 0.010 / 0.014 ms |
| about 20 KB JSON (compressed on disk) | 0.17 / 0.19 ms | 0.20 / 0.22 ms |

Including the batched bookkeeping writes, the mean 1 KB hit is 0.010 ms (memory) and 0.013 ms (SQLite). The memory layer gains little: JSON parsing is still done on every hit. `put`: p50 0.021 ms (1 KB), 0.35 ms (20 KB).

Embedding throughput, 512 distinct texts (mean 134 MiniLM tokens), in texts per second:

| Embedder | cold | cached, memory | cached, SQLite |
|---|---|---|---|
| MiniLM int8, batch 8 | 105 | 132,000 | 53,000 |
| Hashing | 1,700 | 46,000 | 55,000 |

**Batch effect.** The int8 model's output depends slightly on what else is in the batch: over 64 texts, cosine between the batched and the one-at-a-time vector was 0.992 at worst, 0.996 on average. The cache keeps whichever was computed first, so a rebuilt cache may not give bit-identical vectors.

Hit rates and time saved on a real corpus have not been measured; `stats()` reports them in use.
