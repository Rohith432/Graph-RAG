# R5: Graph retrieval and evaluation

Levels: [primary-read] = paper, docs or code opened; [secondary]; [abstract-only]; [unverified] = background knowledge or my own proposal. All starting parameters are untested here: **not measured**.

## Findings
- Microsoft local search: match query to entities, pull neighbours, relationships, community reports and source chunks, rank and fit one context [primary-read]. Current code defaults: 10 entities, 10 relationships, 12k tokens, text share 0.5, community share 0.15 [primary-read].
- Global search: shuffle community summaries into batches, map each to a partial answer scored 0-100, drop zeros, reduce best-first [primary-read]. The paper used 8k windows; current code says 12k [primary-read].
- HippoRAG 2: phrase and passage nodes, synonym edges above 0.8, top-5 query-to-triple matches, LLM triple filter, dense fallback if none survive, PPR damping 0.5, passage reset = similarity x 0.05, at most 5 phrase seeds [primary-read]. Reported MuSiQue R@5: 74.7 full, 63.7 without passage nodes, 73.0 without the filter [primary-read]. So the filter matters least, which favours offline mode.
- Its code divides each fact score by the entity's chunk count (hub penalty), averages over facts, and runs igraph prpack PPR undirected and weighted [primary-read].
- RRF: sum of 1/(k+rank), k=60, insensitive from 10 to 100 in the pilot [primary-read].
- LLM abstention: strong models tend to answer wrongly rather than abstain when context is insufficient [abstract-only].

## Recommended algorithms (starting values)
1. **Lexical + dense:** BM25 (k1=1.2, b=0.75) and cosine, top 50 each [unverified]. Without an embedding model, call the dense leg what it is (e.g. TF-IDF/LSA), not semantic.
2. **Entity linking:** exact/alias match first, then similarity; at most 5 seeds.
3. **PPR:** graph = entity + passage nodes; edges: relations (weight = log(1 + supporting quotes)), mentions (1), synonyms (similarity). Entity reset = link score / chunk count. Passage reset = 0.05 x min-max similarity. Normalize to sum 1. damping=0.5 (probability of following an edge), undirected projection; keep direction for citations. No seeds: return hybrid results. Tune on dev: damping {0.5, 0.7, 0.85}, passage weight {0.01, 0.05, 0.1}.
4. **Local context:** 10 entities, 10 relations, then passages; 8k tokens to start.
5. **Multi-hop paths** [unverified, my design]: between each seed pair, enumerate simple paths of at most 3 edges (beam 50). Score = geometric mean of edge relevance x product over intermediate nodes of 1/log2(2+degree). Keep top 5; each edge brings its quote. With one seed, beam-expand 2 hops.
6. **Global:** map-reduce over one community level, fixed shuffle seed, capped batches. Offline: rank community reports and return extractive summaries, labelled as such.
7. **Fusion:** RRF k=60 over BM25, dense, PPR, top 10 out. Compare with and without PPR.
8. **Reranking** [unverified]: optional cross-encoder on top 30 behind an interface; weights are usually on Hugging Face, which the shell cannot reach. Default off.
9. **Abstention** [unverified design]: abstain if no seed links and top BM25/dense scores are under thresholds, or (with an LLM) a sufficiency check fails. Fit thresholds on dev. Do not threshold RRF scores (rank-based) or raw PPR mass (graph-size dependent).

## Metric definitions
Per question, G = gold evidence set, ranking r1..rk; average over answerable questions. Definitions in this table are standard ones [unverified against a source] except pairwise [primary-read].

| Metric | Definition |
|---|---|
| Recall@k / Precision@k | hits in top k / \|G\|; hits / k (k fixed even if fewer returned) |
| Hit@k | 1 if any hit in top k |
| MRR | 1/rank of first hit, 0 if none in the cut-off |
| nDCG@k | DCG = sum rel_i/log2(i+1), divided by ideal DCG; binary rel unless graded |
| All-evidence@k | 1 if all of G is in top k (use for multi-hop) |
| Path | edge P/R/F1 against gold path(s), best match; plus exact-connected-path rate |
| Entity P/R/F1 | one-to-one match on normalized name or gold alias + type; report untyped too |
| Relation P/R/F1 | strict: both ends matched, direction (unless symmetric), mapped relation type; relaxed: endpoints only. Dedupe first; micro and macro |
| Pairwise ER | over same-cluster mention pairs: P = shared/predicted, R = shared/gold, F1 |
| B-cubed | per mention m, predicted cluster C, gold L: P = \|C∩L\|/\|C\|, R = \|C∩L\|/\|L\|; average over mentions, then F1 |
| Abstention | precision and recall of "abstained" against "unanswerable"; also false-abstain rate and accuracy on answered plus coverage |

Report pairwise with B-cubed: pairwise ignores singletons and can look optimistic [primary-read].

Gold evidence = (document, quote span); a chunk is a hit if it contains the span, so labels survive re-chunking. Count a repeated span once in recall and nDCG.

**Citations (ALCE)** [primary-read]: recall = share of statements with at least one citation whose cited passages jointly entail them; a citation is precise if its statement is recalled and it is not redundant-irrelevant (fails alone while the others suffice). ALCE uses a T5-11B NLI judge, too large for this machine.
**RAGAS faithfulness** [primary-read]: supported claims / all claims in the answer. Faithfulness is not correctness.

## Deterministic (no LLM) vs judged
**Deterministic** given gold labels: every table metric, latency, token counts, citation-ID validity (cited chunk exists and was retrieved), verbatim quote presence, gold-span citation P/R, answer exact match/token F1 for short answers.
**Needs LLM or NLI:** claim splitting, entailment (ALCE, RAGAS), comprehensiveness/diversity. String overlap is only a proxy; name it so. Offline extractive answers score near-perfect on quote presence by construction, so that is an integrity check, not a quality result.

## LLM-judge pitfalls
One GraphRAG re-evaluation found answer-order swaps moving win rates over 30%, a 25-token length gap giving over 50% win-rate gap, winners flipping across trials, and identical systems splitting 90/10 [primary-read]. Mitigate: judge both orders, match lengths, repeat trials, allow ties, score claims against gold, use a different model family from the generator [unverified for the last], hand-check a sample.

## Question set and statistics
- 100 questions [proposal]: 30 single-fact, 25 two-hop, 10 three-hop, 10 alias/ambiguity, 10 global/aggregation, 15 unanswerable (including near-misses with real entities).
- Each: id, type, answer and aliases, evidence spans, gold entities/path, answerable flag. Write from source documents, not from the extracted graph (that favours the graph). Human-check all LLM drafts.
- Split stratified 40 dev / 60 test. Near-duplicates and shared evidence stay on one side. Freeze test (hash it); tune only on dev; run test once per release and log every run.
- Compare paired per question: mean difference, 95% bootstrap interval (10,000 resamples, fixed seed), two-sided paired randomization (sign-flip) test. Randomization, bootstrap and t-test largely agree; Wilcoxon and sign tests are discouraged (study at 50 topics) [primary-read]. Holm-correct multiple comparisons [unverified].
- Resolution is coarse: if paired differences have SD 0.3, n=60 gives about ±0.08 (1.96 x 0.3/√60). Per-type cells (6-18 test items) are descriptive only.

## Trade-offs, contradictions, uncertainties
- PPR needs good extraction and linking; on a small corpus hybrid BM25+dense may tie or win. Keep it as the baseline and report either way.
- HippoRAG 2 values were tuned with a strong embedder and LLM; they may not transfer. Its paper says "up to k" seeds in one place and fixes 5 in another; the chunk-count penalty was seen in current code and may differ from the paper's runs.
- Path scoring, abstention rule, split sizes: my proposals, not literature results.
