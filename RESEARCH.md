# Research report

Eight agents researched separate domains in parallel, each without seeing the others' work. Full notes with evidence levels:
`research/notes/R1..R8`. Sources: [research/research_index.json](research/research_index.json) (156 entries),
[research/references.json](research/references.json).

**Read this first.** Most web pages were read through a summarising fetch tool. Re-check any figure against the original
before quoting it elsewhere. Nothing in this file is a result of this project except where it says "measured here".

## What changed the design

1. **GraphRAG does not beat plain retrieval in general.** Graph methods tend to help multi-hop and synthesis questions, while
   plain retrieval matches or beats them on simple lookup (2502.11371, 2506.05690). So keyword, vector and hybrid search stay
   in the product as baselines and every benchmark compares against them.
2. **LLM-judged win rates are unreliable.** One re-evaluation (2506.06331) found that a system could "beat" an identical copy of
   itself. So this project's headline numbers are deterministic, scored against written gold evidence.
3. **Find evidence with the graph, answer from the text.** The best-supported pattern is PageRank over entities and passages,
   then answering from the source passages (HippoRAG 2, 2502.14802; 2609.18099).
4. **No system read keeps a verified quote per relationship.** This one does, because citations are a core requirement.
5. **Prompt defences are not a security boundary.** Adaptive attacks exceeded 95% success against common ones. The model gets no
   tools, and every quote is checked by code.
6. **Poisoning is cheap.** Anyone who can add text can add false relationships. Support therefore counts distinct documents, and
   disagreements are shown instead of resolved silently.
7. **Kuzu is archived** (October 2025), and SQLite was faster in the micro-benchmark measured here, so SQLite holds the graph.
8. **Semantic answer caching has no safe fixed threshold** (vCache). Only exact answers are reused.

## By domain

| Domain | Notes | Main outcome |
|---|---|---|
| GraphRAG systems | [R1](research/notes/R1-architectures.md) | Adopt patterns, not frameworks |
| Papers | [R2](research/notes/R2-papers.md) | Keep strong baselines; conservative entity merging |
| Knowledge graphs | [R3](research/notes/R3-knowledge-graph.md) | Assertion + evidence model, closed ontology |
| Graph databases | [R4](research/notes/R4-graph-databases.md) | SQLite, with LadybugDB or Neo4j as a fallback |
| Retrieval and evaluation | [R5](research/notes/R5-retrieval-evaluation.md) | PageRank + rank fusion; paired tests; dev/test split |
| Caching and tokens | [R6](research/notes/R6-caching-tokens.md) | Content-addressed SQLite cache; routing table |
| Security | [R7](research/notes/R7-security.md) | Controls with acceptance tests |
| Tooling | [R8](research/notes/R8-tooling.md) | Pinned, permissively licensed stack |

## Gaps
Not read: the dependency-parser extraction paper 2507.03226 (blocked), the full HippoRAG 2 and GraphRAG papers (partly read).
Gemini prices come from an older enterprise page, and two Gemini model ids are guesses marked `"verified": false` in the code.
