# Architecture decisions

Evidence lives in `research/notes/R1..R8`. "Measured" means measured in this repository; everything else is cited there.

## Scorecard

Ratings are a judgement from the research (documentation, code and papers), **not** benchmark results: + good, o fair, - poor for this project.

| Criterion | A MS GraphRAG | B LightRAG | C HippoRAG 2 | D Neo4j GraphRAG | E Custom KG + vector | F Hybrid of several systems |
|---|---|---|---|---|---|---|
| Entity / relation extraction | + | + | o (open triples) | + (schema-guided) | + (closed schema, quotes checked) | + |
| Graph construction accuracy controls | o | o | o | + | + | o |
| Multi-hop QA | o | o | + (PageRank) | o | + (PageRank pattern adopted) | + |
| Local search | + | + | + | + | + | + |
| Global search, communities | + | - (none) | - (none) | - (none seen) | + (pattern adopted) | + |
| Quote-level provenance | - | - | - | o | + | - |
| Indexing cost | - | o | o | o | + (no LLM for communities) | - |
| Query latency, tokens | - (global) | - | + | o | + | - |
| Caching | o | + | o | - | + | o |
| Incremental edits and deletes | - (new files only in the code read) | + | + | - (manual) | + | - |
| Scalability | + | + | o | + | o (single machine) | o |
| Maintainability | o (maintenance mode) | o | - (pins old torch) | + | o (we own the code) | - |
| Development effort | + | + | o | o | - | - |

## D1. Own pipeline, borrowed patterns (option E)
None of the five systems read keeps a verified quote for every entity and relationship, which this project requires.
Borrowed: GraphRAG's community reports and local/global split; HippoRAG's Personalized PageRank over entity **and** passage
nodes; LightRAG's rebuild-from-cached-extractions deletion. Rejected: option F (stacking whole frameworks multiplies cost
and failure modes). Cost of this choice: we maintain the code.

## D2. SQLite as the property-graph store, plus an in-memory projection
Measured (20k nodes, 80k edges, `experiments/graph_store_microbench.json`): 2-hop p50 0.060 ms in SQLite, 0.58 ms in Ladybug,
2.59 ms in Kuzu. Kuzu was archived in October 2025. Neo4j/Memgraph/Arango need a server and Docker could not be tested here.
Fallback if Cypher or much larger graphs are needed: LadybugDB or Neo4j behind the `GraphStore` interface.
Not tested: graphs beyond 80k edges or traversals deeper than 2 hops in the store itself.

## D3. Relationships are assertions with evidence, never co-occurrence
Each assertion has one or more evidence rows: document, chunk, verbatim quote, offsets, extractor. A quote that is not an
exact substring of its chunk is rejected. This proves a document *said* it, not that it is true. Entity-to-chunk mention
edges exist for ranking only and are never shown as relationships.

## D4. The graph is a pure function of stored raw extractions
Raw per-chunk extractions are kept; entities, assertions and conflicts are re-derived after each change and only changed
rows are written. Deletes and edits are therefore correct by construction and testable as `incremental == full rebuild`.
In a batch of new files the refresh is spaced out to about a tenth of the indexing time, and always done at the end. Until then new
files are searchable but may be missing from the graph. Edits and deletes always refresh at once.

## D5. Precision-first entity resolution
Exact normalised names, aliases stated in the text, and very close spellings merge. Uncertain pairs stay separate and are
linked as `possible_same_as`. False merges corrupt many answers; false splits are visible and fixable.

## D6. Conflicts are shown, not resolved by upload order
Single-valued relations with different values become `disputed` and both are cited. One supersedes the other only when the
text itself gives dates or says so.

## D7. Communities: hierarchical Leiden from graspologic-native, per permission scope
MIT licensed. igraph and leidenalg are GPL. NetworkX 3.7's `leiden_communities` gave poor partitions in two agents'
independent checks. Communities and summaries are built only from documents the reader may see, so summaries cannot leak.

## D8. Retrieval: BM25 + dense + PageRank fused by reciprocal rank
The published evidence does not support "GraphRAG beats RAG" in general: graphs help multi-hop and synthesis questions, plain
retrieval often wins on lookup (R2). So the vector and keyword baselines stay in the product and in every benchmark.

## D9. Answers come from source passages and may abstain
The graph finds evidence; the answer cites original chunks. Each citation quote is checked. Weak evidence means no answer.

## D10. Cache in SQLite, content-addressed, exact match only
Redis adds a server without a measured need; diskcache uses pickle (CVE-2025-69872). Semantic answer caching is not
implemented: published work reports no safe fixed similarity threshold (R6).

## D11. Cloud-provider-neutral LLM layer with an offline mode
Anthropic, OpenAI, Google, xAI and OpenRouter sit behind one interface with no tools. Offline mode uses spaCy, dependency
patterns and extractive answers, so everything runs and is testable without a key. It is weaker and labelled as such.

## D12. Two extraction calls per chunk in LLM mode
Entities and relationships are separate stages so each has its own cache and can be changed alone. Trade-off: more input
tokens than one combined call. Revisit when real API usage can be measured.

## D13. Local embeddings: all-MiniLM-L6-v2 (int8 ONNX)
Hugging Face is unreachable from the build environment, so the weights come from an npm package with pinned SHA-256 hashes
(identical bytes in three unrelated packages, not checked against the original). Never committed. Fallback: hashing vectors.

## D14. Conversations: history interprets a question, it is never evidence
Each message is classified, rewritten to a standalone question when it depends on earlier turns, and searched again with the reader's
current permissions. Only passages found in this turn can be cited. Research: `research/reports/conversation-and-standards.md`.
Facts are stored only when the user asks, per user, visible and deletable: shared or automatic memory is easy to poison.

## D15. Intent: rules first, then a small local classifier, then an LLM only when unsure
The result chooses a search strategy. It never grants access. Whether documents can answer is decided after retrieval, not by wording.

## D16. Prompts are versioned files
One file per task with id, version and output schema. The version is part of cache keys and is recorded with each answer. Prompts hold no
secrets and no access rules, because both can be extracted or ignored.

## D17. Names are merged within an access group, never across
Otherwise a document the reader cannot see could change what they see. The same exact name in two groups is still one entity.
Cost: an alias stated only in one group does not merge names in another.

## D18. A question is repaired and rephrased before the search, and the typed one is shown next to it
Order: spelling, then command or question, then wording, then the search strategy. Spelling uses only words the reader may see, and the words
around a typing error choose between candidates, because the commonest one is often wrong ("suger" is as close to "super"). Other wordings are
searched with half the weight, since [studies](research/reports/question-rewriting-before-search.md) find that expansion can hurt good search. A model's
rephrasing must keep names, numbers and negations, or the rules' version stands.

## D19. A local cross-encoder chooses the answer sentence when the rules find none
ms-marco-MiniLM-L-6-v2, 91 MB, on the CPU. It knows that "cutting begins" answers "when to harvest". It cannot tell a passage that answers from one
that is merely on the topic, so names, years, the kind of answer and the relation asked for are still checked by rules, and its score has to be
high or stand well above all other sentences. Cost: more wrong answers than before (EVALUATION.md, section 4). `GRAPHRAG_JUDGE=false` turns it off.
