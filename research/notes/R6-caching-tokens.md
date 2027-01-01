# R6: Caching and token optimization (read 2027-01-01)

Evidence tags: **[P]** primary-read (some fetches returned truncated or stored copies), **[S]** secondary, **[U]** unverified (my knowledge or design judgment). Savings and hit rates for this app: not measured.

## 1. Provider prompt caching

| Provider | Min prefix | TTL | Write / read (x input) | Usage fields |
|---|---|---|---|---|
| Anthropic [P] | 512 (current 5.5/5.6 models; older 1024–4096) | 5m default, 1h opt-in; refreshed on use | 1.25 (5m), 2 (1h) / 0.1; 0.05 on Opus 5.6, Sonnet 5.6; 0.025 Fable 5.2 | `cache_read_input_tokens`, `cache_creation_input_tokens`; `input_tokens` excludes both |
| OpenAI GPT-5.6+ [P] | 1024 | `prompt_cache_options.ttl` 30m default, 12h | 1.25 (30m), 2.5 (12h) / 0.1; 0.05 on 6.1 Terra, 6.2 Sol | `input_tokens_details.cached_tokens`, `.cache_write_tokens` |
| Gemini [P] | 4096 (3.8 Flash, 4 Argon); 2048 (2.5) | implicit; TTL not stated | cached = 0.1 (3.8 Flash), 0.05 (Argon); explicit storage about $1/MTok-hour (Cloud page) | `usage.total_cached_tokens` (Interactions API) |
| xAI [P] | not stated | not stated (eviction) | no write fee listed / 0.10–0.25 by model | `…_tokens_details.cached_tokens`; set `prompt_cache_key` or `x-grok-conv-id` |
| OpenRouter [P] | per upstream | per upstream; sticky session 10 min | per upstream | `prompt_tokens_details.cached_tokens`, `.cache_write_tokens`, `cache_discount` |

Rules that matter:
- Exact prefix match. Anthropic orders tools, system, messages; max 4 breakpoints, 20-block lookback; below-minimum prompts silently do not cache; changing tools invalidates all [P]. Isolation is per organization, and per workspace on the first-party API [P]. OpenAI does not share across organizations [P].
- OpenRouter also has opt-in **response** caching (`X-OpenRouter-Cache: true`; TTL 300 s default, 1–86400; exact request hash; hits free) [P]. Leave it off; the local cache is inspectable.

**Do:** put stable instructions, ontology, schema and examples first; chunk/question last; no timestamps or unsorted JSON in the prefix. Send one request first, then fan out (a cache entry may not exist until the first response starts [U]). Anthropic 5m write pays back on one reuse, 1h needs two (arithmetic from the multipliers). For 4096-minimum models a short extraction prompt will not cache; do not pad it without measuring.

## 2. Batch
- Anthropic: 50% off input/output; stacks with cache multipliers; concurrent batch items may miss each other's writes (OpenRouter's note) [P/S]. No `max_tokens: 0` pre-warm inside batches [P].
- OpenAI: 50% off, 24h window, 50k requests/200 MB, includes embeddings, results unordered (use `custom_id`) [P].
- Gemini: half price on the Cloud price list [P].
- xAI: only 20% off [P].

Use batch for offline bulk extraction and community reports, never for queries. Persist batch ids so a restart does not resubmit.

## 3. Models and prices (USD per MTok, input/output; official pages, 2027-01-01)

| Provider | Small | Medium | Large |
|---|---|---|---|
| Anthropic | `claude-haiku-5-5` 0.10/0.50 (>100k prompt: 0.50/2.50) | `claude-sonnet-5-6` 2/10 | `claude-opus-5-6` 4/20 (top: `claude-fable-5-2` 8/40) |
| OpenAI | `gpt-6-luna` 0.10/0.50 | `gpt-6.1-terra` 1/5 | `gpt-6.2-sol` 2/10 (top: `gpt-6.3-astra` 8/40) |
| Gemini | `gemini-3.5-flash-lite`† 0.30/2.50 | `gemini-3.8-flash` 1.50/7.50 | `gemini-4-argon`† 4/20 |
| xAI | `grok-4.3` 1.25/2.50 | `grok-4.7` 2/6 | `grok-4.7` (`grok-5-beta` is limited-access) |

† id string is my guess from the display name [U]. Gemini prices come from Google **Cloud's** enterprise page (copy of 2026-10-27), not the Developer API page, which could not be fetched; 3.8 Flash's promo price ended 2026-12-31. OpenAI long-context rates apply above 272K input; xAI's above 200K.

Embeddings: `text-embedding-3-small` $0.02 (page unclear whether standard or batch) [P]; Gemini Embedding 2 text $0.20, batch $0.10, preview [P]. No Anthropic or xAI embedding price was seen. OpenRouter ids/prices: not read; load its model list at runtime.

### Routing (starting defaults, to be evaluated) [U]
| Task | Tier |
|---|---|
| Parse, chunk, dedup, community detection, exact match | no LLM |
| Entity/relation extraction | small; escalate to medium on schema failure or quote not found in chunk |
| Entity-resolution ambiguous pairs, query classification | small |
| Community reports | small; medium for top-level |
| Final cited answer, local search | medium |
| Global synthesis / hard multi-hop | medium; large only on explicit opt-in |
| Offline mode | deterministic stubs, own cache namespace |

Keep model ids and prices in a dated config file.

## 4. Layer design

Key = SHA-256 of canonical JSON (sorted keys) of: `namespace(corpus_id) | stage | stage_code_version | input hashes | params`. LLM stages add provider, exact model id, prompt-template hash, schema hash, sampling params. Never include API keys. All [U].

| Layer | Extra key inputs | Invalidated by | TTL |
|---|---|---|---|
| Parse/OCR | file bytes hash, parser+OCR versions | new bytes/version | none; GC |
| Chunk | parsed-text hash, chunker config | same | none |
| Extraction (raw + validated) | chunk hash, ontology version | model/prompt/schema | none |
| Embedding | normalized text hash, model, dimensions, task type | model change | none |
| Entity resolution | hashes of both records, rules version | either record | none |
| Graph | set of live extraction keys | document add/edit/delete | rebuild/patch |
| Community detection | edge-list hash, algorithm, seed | graph change | none |
| Community report | sorted member entity+edge content hashes | any member change | none |
| Query embedding | query, model | model | LRU |
| Retrieval | query, filters, top-k, index_version | index_version bump | session |
| Answer (exact) | query, history hash, context hash, model | any | 24h |

Provenance chunk ids should come from (document id, chunk hash), so identical text in two documents shares extraction output but keeps separate provenance. Cache hits never cross corpus namespaces.

### Incremental indexing
Store `artifact -> input keys` edges. On change: diff documents by **content hash**; extract only new chunks; remove deleted chunks' evidence; drop entities/relations with no evidence left; recluster; regenerate only reports whose member hash changed; bump `index_version` atomically after success. Microsoft GraphRAG's `incremental_index.py` detects new/deleted documents by title [P], so a same-title edit would not appear in that delta (inference; other code not read). Reclustering may reshuffle many communities; measure churn [U].

## 5. Semantic caching
vCache reports that correct and incorrect hits have overlapping similarity scores, no single threshold works well, and GPTCache's error rate grew with volume; its per-entry method assumes i.i.d. prompts [P, author-reported, partial read]. Likely false hits here: negation, swapped entity, changed date/number, reversed relation direction, follow-ups lacking history, stale index [U].

**Recommendation:** exact cache only by default (normalize whitespace/Unicode, not meaning). If semantic is added: off by default, same namespace+index_version+filters, matching extracted entities and numbers, shown as "similar earlier answer" with a re-run button, and evaluated on adversarial paraphrase pairs.

## 6. Token budget [U]
Per query, set a hard input cap (config, e.g. 8k) split across instructions, history, graph facts, community reports and source quotes; fill by rank, dedupe chunks, keep whole cited quotes, cap output. Global search: rank and cap reports before map-reduce. Keep a ledger per call: stage, model, uncached/cached/write/output tokens, local-cache hit; normalize provider fields (Anthropic excludes cached from input; others likely include it).

## 7. Backends (single machine)

| Backend | For | Against |
|---|---|---|
| In-memory LRU | fastest, simple | lost on restart |
| Redis | TTL, eviction | extra server; persistence to configure |
| SQLite (WAL) | stdlib, transactions, dependency queries | single writer; own eviction |
| diskcache | ready-made eviction | pickle by default; CVE-2025-69872, through 5.6.3: write access to the directory gives code execution [P] |

**Recommend SQLite plus a small in-memory LRU**, JSON/raw float bytes only, never pickle; large blobs as hash-named files; cache directory owner-only and gitignored. Redis not needed. (Backend traits other than the CVE: [U].)

## Contradictions and gaps
- OpenRouter's page (copy of 2026-11-04) gives OpenAI reads 0.25–0.5x, Gemini reads 0.25x and Gemini 2.5 Flash minimum 1024; first-party pages give 0.1/0.05x, 0.05–0.1x and 2048. Use first-party values.
- Gemini Developer API pricing, cache TTL, and non-Flash ids: not verified.
- PyPI lists diskcache 5.6.4; whether it fixes the CVE was not checked.
