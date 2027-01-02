# R1: GraphRAG system architectures (checked 2027-01-01)

Evidence: [P] primary-read, [S] secondary, [A] abstract-only, [U] unverified (general knowledge or inference). Nothing was installed, run or benchmarked here.

## Findings

### Microsoft GraphRAG (graphrag 3.3.0, MIT)
- The README says the project is largely in maintenance mode: bug and dependency/CVE fixes, no new features or PRs. [P]
- Standard indexing uses an LLM for entity/relation extraction, description summarising and community reports (claims optional); Leiden hierarchy. Extraction is estimated at ~75% of indexing cost. [P]
- FastGraphRAG: noun phrases via NLTK/spaCy, relations are co-occurrence, LLM still writes community reports. Cheaper, noisier. [P]
- Query: **local** (entities + graph data + chunks); **global** (map-reduce over community reports, expensive); **DRIFT** (top-K reports give a primer answer and follow-ups, refined by local search); **basic** (plain vector top-k). [P]
- **LazyGraphRAG** (Nov 2024): noun-phrase concept graph, no prior summarisation, LLM relevance tests at query time under a budget. Microsoft reports indexing at vector-RAG cost, 0.1% of full GraphRAG (their claim, not reproduced). The indexing docs list only Standard and Fast; a June 2025 note places it in Microsoft Discovery and Azure Local. Treat it as not available in the OSS library. [P]
- **Incremental update**: new vs deleted documents are diffed by *title*; the update loader returns only the new ones. So in the code path read, an edited file with the same title is skipped and deletions are not applied. [P] Community tables are merged by offsetting the new IDs and concatenating, not re-clustering the combined graph [P for the merge; effect on quality U].
- Provenance: entities and relationships carry `text_unit_ids`, chunks carry `document_id`. No quote field in the output schema. [P]
- Dependencies: pandas 3, pyarrow, spaCy, NLTK, NetworkX, graspologic-native, and three Azure packages as mandatory; Python 3.11-3.13. [P]

### LightRAG (lightrag-hku 1.5.8, MIT)
- Entity/relation graph plus vectors; no community reports. Modes: local, global (relation/theme retrieval, *not* community map-reduce), hybrid, naive, mix (default; graph + chunk vectors). Optional reranker. [P]
- Indexing: LLM call per chunk, plus merge summaries; extraction cache kept. [P]
- Best documented update story of the five: insert, delete by document with affected entities/relations rebuilt from cached extractions, and a read-only deletion preview separating exclusive from shared items. An edited file must be deleted and re-uploaded. [P]
- Citations: references are `reference_id` + `file_path`; chunk text optional. Per-object source chunk lists are capped. No verified quote per edge seen. [P; "no quote" is absence in pages searched]
- Dependencies: light core stores (JSON, nano-vectordb, NetworkX), which the README calls unsuitable for production; PostgreSQL, Neo4j etc. optional. Mandatory deps include google-genai and `pipmaster` (a runtime installer, by name [U]). [P]

### HippoRAG 2 (MIT)
- LLM OpenIE builds a passage/entity/fact graph; retrieval uses Personalized PageRank with LLM filtering online. Aimed at multi-hop; no community summaries. [P/A; internals partly U]
- Paper abstract claims 7% gain on associative tasks over the best embedding model; README claims much cheaper indexing than GraphRAG, RAPTOR, LightRAG. Authors' claims. [A/P]
- Supports `index`, `delete` by `source_id`, passage results with source metadata; provenance is passage-level. [P]
- Dependencies: repo `setup.py` (2.0.0a5) requires torch 2.5.1 and transformers 4.45.2 outright; PyPI's latest is 2.0.0a4 (June 2025), which also requires vLLM. Alpha. [P] Poor fit for 2 CPUs/no GPU [U].

### Neo4j GraphRAG (neo4j-graphrag 1.24.0, Apache-2.0)
- KG builder pipeline: optional lexical graph (`Document`, `Chunk`, `NEXT_CHUNK`, `FROM_DOCUMENT`; entity-to-chunk links are my understanding [U]), schema-guided extraction, resolvers (exact name, spaCy semantic, RapidFuzz). [P] The README example imports the builder from the `experimental` namespace; the builder guide also shows a non-experimental `components` path, so its status is unsettled. [P]
- Retrievers: vector, hybrid, VectorCypher / HybridCypher (vector or hybrid hit, then Cypher traversal), Text2Cypher. [P] No community summarisation seen in what was read. [U]
- Incremental delete/update: not found in the pages searched; do it yourself in Cypher. [U]
- Needs a running Neo4j server (Community edition GPLv3 [U]); Docker is unavailable here.

### LlamaIndex PropertyGraphIndex (llama-index-core 0.14.26, MIT)
- Pluggable extractors (simple, dynamic, strict-schema, implicit) and sub-retrievers (LLM synonym, vector, Text2Cypher, Cypher template, custom), default traversal depth 1; in-memory or external stores; `include_text` returns source chunks. [P] No community/global search in the guide. [P]
- Update: `insert` upserts. Insert code stamps a single source-chunk ID property and skips entity nodes that already exist, so a shared entity appears to keep only its first source. `ref_doc_info` is not implemented. [P code; consequence U until tested]

## Trade-offs

| System | Index LLM cost | Update/delete | Provenance | Global questions | Local-app weight |
|---|---|---|---|---|---|
| MS GraphRAG | high (Fast: medium) | append-only in code read | chunk IDs | strong design (reports) | heavy |
| LightRAG | medium | insert + delete rebuild | file refs, chunk lists | weaker (no reports) | medium |
| HippoRAG 2 | medium-low (authors) | insert + delete | passage | not a target | very heavy (torch) |
| neo4j-graphrag | extraction only | manual | lexical graph | build yourself | server needed |
| LlamaIndex PGI | extraction only | upsert; lossy sources | one chunk ID | none in guide | medium framework |

Cost column is a structural ranking from pipeline stages, not measured. [U]

## Recommendation for this project
**Write a thin own pipeline behind interfaces; adopt none of the five as the core dependency.** None of those read offers quote-level provenance on every entity and relation, which the brief requires.

Adopt as patterns:
1. GraphRAG's table model (documents, chunks, entities, relationships, communities, reports) and its local / global / basic split; DRIFT later.
2. Provenance as a **many-to-many mention table**: (object, document, chunk, quote, offsets). Check the quote occurs in the chunk; reject edges that fail.
3. LightRAG's deletion design: cache extractions per chunk content hash, rebuild only objects the changed document touched, preview exclusive vs shared. Detect change by content hash, not title.
4. Community staleness: hash each community's membership and evidence; re-cluster after changes (cheap at this scale [U]) and regenerate only reports whose hash changed.
5. HippoRAG's Personalized PageRank for multi-hop (NetworkX has `pagerank` with personalisation [U]), seeded by hybrid lexical + vector hits.
6. LazyGraphRAG's idea of a query-time LLM budget.

Offline deterministic mode: a rule-based extractor should emit relations only when a sentence states one (with the quote). Do **not** copy FastGraphRAG/LazyGraphRAG co-occurrence edges as relationships; the brief forbids it. Expect low recall [U].

Dependency candidates (small, not frameworks): SQLite (+FTS5) for storage and NetworkX for graph work. For hierarchical Leiden evaluate `graspologic-native` (used by GraphRAG); check its licence first [U]. python-igraph/leidenalg are GPL [U]. NetworkX Louvain is the fallback. Keep neo4j-graphrag as an optional later adapter.

## Contradictions and uncertainties
- HippoRAG: repo 2.0.0a5 vs PyPI 2.0.0a4, with differing dependencies.
- LightRAG markets efficiency without community reports; that also means its "global" is not GraphRAG's global. Names match, behaviour differs.
- All vendor/author cost and quality figures are unreproduced.
- Not opened: GraphRAG local/global search detail pages, answer citation format, HippoRAG paper body, Neo4j licence, LightRAG deletion source code.
