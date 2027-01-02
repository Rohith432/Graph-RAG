# R2 — Papers: GraphRAG methods and critical evaluations (read 2027-01-01)

**How to read the evidence tags.** [primary-read] = taken from the paper's full text (HTML/PDF), but through WebFetch, which returns a small model's extraction, not raw text. Several long papers were only partly covered (noted per paper). Re-check any number against the paper before quoting it publicly. [unverified] = my inference. No number here was measured by us.

## A. Method papers

### 1. From Local to Global — MS GraphRAG (arXiv 2404.16130) [primary-read, ~first 83%]
- **Problem:** vector RAG cannot answer corpus-wide "sensemaking" questions.
- **Method/architecture:** 600-token chunks; LLM entity/relation extraction with "gleaning" (extra passes for missed entities); exact-string entity matching; hierarchical Leiden; bottom-up community summaries; query-time map-reduce with helpfulness scores.
- **Data:** podcast (~1M tokens; 8,564 nodes, 20,691 edges) and news (~1.7M; 15,754 nodes, 19,520 edges).
- **Evaluation:** 125 generated questions per corpus; pairwise LLM judge; plus claim counting.
- **Results:** global modes beat vector RAG on comprehensiveness 72–83% (podcast) / 72–80% (news), diversity 75–82% / 62–71%; empowerment mixed. Root level C0 uses ~2.3–2.6% of source-text tokens per query. Podcast indexing took 281 min with gpt-4-turbo.
- **Limitations:** two corpora; fabrication not measured; exact-match resolution is a simplification.
- **Insight:** evidence is for *breadth of global answers*, not factual accuracy. Communities are a separate query mode, not the default.

### 2. LightRAG (2410.05779) [primary-read, ~first 89%; limitations section not reached]
- **Problem:** GraphRAG query cost and costly updates.
- **Method:** 1,200-token chunks; LLM extraction, profiling, dedup; low-level and high-level keywords matched by vector search to entities/relations; one-hop expansion; incremental graph merge.
- **Data/eval:** four UltraDomain sets (~0.6M–5.1M tokens), 125 LLM questions each, GPT-4o-mini judge.
- **Results:** overall win rate vs NaiveRAG ~60–85%; vs GraphRAG ~50–55% (on Mix, GraphRAG slightly ahead, 50.4%). Legal set: retrieval <100 tokens/1 call vs ~610,000 tokens for GraphRAG.
- **Limitations:** judge-only evaluation; contradicted by papers 5 and 6.
- **Insight:** borrow incremental merge and entity/relation vector index; do not borrow the quality claims.

### 3. HippoRAG (2405.14831) [primary-read, partial; appendices on errors/cost not reached]
- **Problem:** multi-hop retrieval across passages in one step.
- **Method:** LLM OpenIE (GPT-3.5) to a schemaless graph; synonym edges where embedding cosine >0.8; Personalized PageRank (damping 0.5) seeded from query entities; node specificity (1 / number of source passages).
- **Data:** MuSiQue, 2Wiki, HotpotQA, 1,000 questions each (6k–12k passages).
- **Results (ColBERTv2 variant vs ColBERTv2 alone, R@5):** MuSiQue 51.9 vs 49.2; 2Wiki 89.1 vs 68.2; HotpotQA 77.7 vs 79.3 (worse). QA F1: 29.8/26.4, 59.5/43.3, 55.0/57.7.
- **Limitations:** most errors from NER/OpenIE; weaker on long documents; large-scale not validated.
- **Insight:** PPR is cheap on CPU [unverified for our sizes]; the gain depends heavily on the dataset.

### 4. HippoRAG 2 (2502.14802) [primary-read, partial: cost and error appendices not reached]
- **Problem:** HippoRAG lost context by being entity-centric.
- **Method:** passage nodes linked to phrases by "contains" edges; query matched to whole triples; LLM filter over triples; passages also seed PPR.
- **Data:** NQ, PopQA, MuSiQue, 2Wiki, HotpotQA (1,000 each), LV-Eval, NarrativeQA.
- **Results:** average passage recall@5: HippoRAG 2 78.2, NV-Embed-v2 73.4, GritLM 72.2, HippoRAG 63.8, BM25 55.1. QA F1 average (Llama-3.3-70B): HippoRAG 2 59.8, dense NV-Embed-v2 57.0, HippoRAG 53.1, GraphRAG 49.6, RAPTOR 48.8, LightRAG 6.6.
- **Ablations (R@5 avg over MuSiQue/2Wiki/HotpotQA):** full 87.1; NER-to-node linking 74.6; query-to-node 59.6; no passage nodes 81.0; no LLM filter 86.4.
- **Limitations:** no limitations section seen. The LightRAG figure is so low it suggests a harness or output-format mismatch [unverified]; do not cite it as LightRAG's quality.
- **Insight:** query-to-triple linking and passage nodes matter far more than the LLM filter. A strong dense retriever is only ~3 F1 points behind.

## B. Critical evaluations

### 5. RAG vs. GraphRAG: A Systematic Evaluation (2502.11371v3) [primary-read]
- **Problem/method:** same tasks for dense RAG (256-token chunks, top-10), KG-GraphRAG, Community-GraphRAG local/global, HippoRAG2, RAPTOR; graphs built with GPT-4o-mini; Llama-3.1 8B/70B generators.
- **Data:** NQ, HotpotQA, MultiHop-RAG, NovelQA, four query-summarization sets.
- **Results (8B):** NQ F1: RAG 64.78, local 63.01, HippoRAG2 61.03, KG-triples-only 34.28. HotpotQA: HippoRAG2 63.01, local 61.66, RAG 60.04. MultiHop-RAG: HippoRAG2 70.27, local 69.01, RAG 67.02, triples-only 41.24. Temporal: local 50.60 vs RAG 30.70. Unanswerable ("Null"): RAG 96.01 vs global 19.27. QMSum ROUGE-2: RAG 6.32, local 5.64, global 3.23 (global was also worst on the other summarization sets).
- **Key findings:** only ~65.5–65.8% of NQ/HotpotQA answer entities appear in the built KGs; combining RAG and graph retrieval helped at 70B (+6.4% over best baseline on MultiHop-RAG, 77.62) but hurt on Null queries at 8B; LLM-judge verdicts changed, sometimes reversed, when answer order was swapped. Community graph construction 5,560s vs 135s for RAG indexing.
- **Limitations:** noisy/incomplete graphs, overhead; no dedicated section.

### 6. Unbiased Evaluation Framework for GraphRAG (2506.06331v2) [primary-read]
- **Problem:** vague generated questions and biased LLM judges inflate gains.
- **Method:** questions sampled from graph nodes/edges/subgraphs; length alignment, both answer orders, repeated trials, ties allowed.
- **Data:** UltraDomain subsets; gpt-4o-mini judge and generator.
- **Results:** order alone moved win rates >30%; a 25-token length gap (~200-token answers) moved the gap >50%; one LightRAG instance "beat" an identical copy 90% under the usual protocol. LightRAG vs NaiveRAG on Agriculture: 66.70% originally reported, 39.06% re-evaluated; NaiveRAG ranked above LightRAG.
- **Limitations:** single judge model; 15% of pairs dropped by length alignment.
- **Insight:** never report single-order pairwise judge win rates.

### 7. GraphRAG-Bench, "When to use Graphs in RAG" (2506.05690v3, ICLR 2026 poster) [primary-read, ~first 46%; limitations not reached]
- **Problem/method:** benchmark over four levels (fact, complex reasoning, summarization, creative) on medical guidelines and novels; scores construction, retrieval, generation.
- **Results (novel, GPT-4o-mini, fact-retrieval ACC):** RAG+rerank 60.92, HippoRAG2 60.14, RAG 58.76, LightRAG 58.62, MS-GraphRAG 49.29. Complex reasoning: HippoRAG2 53.38, MS-GraphRAG 50.93, RAG 41.35–42.93. Evidence recall (fact): RAG+rerank 83.21 vs HippoRAG 80.44 (novel); 87.83 vs HippoRAG2 78.70 (medical).
- **Token cost (avg, novel):** RAG 879, HippoRAG2 1,008, MS-local 38,707, LightRAG 100,832, MS-global 331,375.
- **Insight:** route by question type. Graph helps multi-hop/synthesis, not lookup. (Graph density also differs widely: average degree HippoRAG2 8.75, MS-GraphRAG 1.48.)

## C. Construction, entity resolution, lightweight retrieval

### 8. DEG-RAG, denoising KGs (2510.14271) [primary-read]
- **Problem/method:** duplicates and bad triples; block (k-means, type, neighbours) → embedding match → merge or synonym link; LLM scores triples and drops low ones (<0.2).
- **Data/eval:** UltraDomain; LightRAG, HippoRAG, local/global GraphRAG; LLM pairwise win rate.
- **Results:** entities down ~40%, relations ~26–62%; cleaned-vs-original win rates 50.0–58.4%. Entity resolution mattered more than triple filtering (figure values not read).
- **Limitations:** four small datasets; LLM-judge calibration; short-name graphs resolve poorly.
- **Insight/caution:** it supports "much smaller graph, quality not worse". Margins of 50–58% are inside the judge noise paper 6 describes, so "ER improves answers" is weakly supported.

### 9. SPRIG, CPU-only linear GraphRAG (2602.23372, 2026) [primary-read, ~first 86%]
- **Problem/method:** no-LLM indexing: spaCy or regex NER → entity–document bipartite graph (TF-IDF weights) → PPR seeded by entities or BM25/dense hits; top 1% hub entities pruned.
- **Data:** HotpotQA (7,405 q, 66,581 passages), 2Wiki (10,000 q, 45,902).
- **Results (Recall@10 HotpotQA / 2Wiki):** BM25 .742/.643; dense .811/.609; RRF hybrid .851/.697; graph+dense .844/.747; graph-RRF .867/.794. spaCy graph build ~9–10 ms/doc.
- **Limitations:** no head-to-head with LLM GraphRAG; no entity linking/coreference or NER gold; weak end-to-end QA; slower queries than dense.
- **Insight:** the most relevant paper for our offline mode. Note its edges are *mentions*, not relationships: label them so, per the project rule.

### 10. EffiRAG, "When Is Graph Structure Worth Its Cost?" (2609.18099, 2026) [primary-read]
- **Problem/method:** one bounded extraction per chunk, no community summaries; graph locates evidence, generator reads the original chunks under a 3,000-token budget.
- **Data:** 120 LLM-written queries on UltraDomain samples; 100-question slices of three multi-hop sets.
- **Results:** beats LightRAG-hybrid 93–7 (20 split) at 57% lower cost; multi-hop EM/F1 .460/.583 vs HippoRAG2 .447/.570 (judge slightly favoured HippoRAG2). Ablations: grounding in source chunks was the main contributor; routing/budgeting/compression added no clear gain.
- **Limitations:** tiny, LLM-judged, one answer model and judge.
- **Insight:** answer from chunks, use the graph to find them.

### 11. Is GraphRAG Needed? (2606.25656, 2026) [primary-read]
- **Problem/method:** nine basic/graph/modular/agentic setups on STaRK-Prime (medical KB, ~129K entities), Claude 3.7 Sonnet, human-written queries.
- **Results (Hit@1):** documents + 1-hop relations as text 0.697 beat vector+KG hybrid 0.642–0.651; KG-only 0.138; agent with only a document retriever best at 0.688, and adding a KG tool lowered it to 0.606.
- **Limitations:** one dataset and model; no faithfulness measure.
- **Insight:** simple neighbor context can capture the benefit.

### Not read
- "Towards Practical GraphRAG" (2507.03226; dependency-parser extraction): blocked by the fetch service's rate limit on two tries; seen in search results only. So **LLM-free relation-extraction quality is not covered here** [unverified]; also not read: 2604.08752 (relation extraction, LLM vs graph parsers; title only).

## D. Trade-offs, contradictions, uncertainties
- LightRAG's wins over NaiveRAG (paper 2) vs losses in paper 6; HippoRAG 2 vs RAG differs by benchmark (slightly ahead on multi-hop, behind on NQ in paper 5, behind RAG+rerank on fact recall in paper 7).
- Most quality claims for global/summary methods rest on LLM judges; on ROUGE/F1 tasks with references, global community search did poorly (paper 5).
- Graph cost is concentrated in LLM extraction and community summaries.
- Baseline strength varies (reranker, hybrid), which changes conclusions.
- Benchmarks are English, mostly Wikipedia-style or LLM-questioned; transfer to users' private documents is not shown.
- None of the read material addresses prompt injection via extraction, or per-claim citation correctness; both need separate research and our own tests.

## E. Recommendation for this project
1. Keep a strong non-graph baseline in the app: BM25 + dense (if a local/provider embedder exists) fused with RRF; optional reranker. Show it side by side with graph retrieval.
2. Default retrieval = hybrid seeds → Personalized PageRank over a graph with entity **and chunk** nodes → return chunks; answer from chunk text with citations (papers 4, 9, 10).
3. Make community summaries a separate, lazily built "global" mode; do not use it for factual questions.
4. LLM extraction: one pass per chunk with quote-level provenance; gleaning optional. Reject triples whose quote is not in the chunk (our design rule, not paper-tested).
5. Offline mode: heuristic/spaCy NER with `mentions` edges, plus only explicit pattern-based relations carrying a quote. State that its relation recall is not measured.
6. Entity resolution: conservative, deterministic-first (normalise, acronym/alias, type-compatible blocking), embedding merge optional; keep merges reversible as synonym links.
7. Evaluate with a small hand-written gold set: evidence recall@k, EM/F1, citation-quote validity, unanswerable questions (abstention), temporal and multi-hop splits, token and latency cost. If an LLM judge is used: both orders, length control, repeats, ties, and an A-vs-A sanity check.

## F. What the evidence supports
**Supported:** graph methods can help multi-hop/synthesis retrieval; community summaries broaden global answers (judge-based); hybrids are often at least as good as either alone; judge-only win rates are unreliable; graph indexing/querying can cost far more.
**Not supported:** "GraphRAG beats RAG" in general; better factual accuracy on simple lookup; lower hallucination (not measured in these reads); that entity resolution clearly improves answer accuracy; that our offline mode will match LLM-built graphs; any performance figure for our app (not measured).
