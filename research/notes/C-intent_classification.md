# Intent classification and query routing for retrieval-augmented QA

## Q1. Which intent taxonomies are used, and which are worth distinguishing because they change system behaviour?

### Takeaway
I found no single standard taxonomy. Published routers use about three complexity or type classes, while conversational benchmarks treat "needs history", "ambiguous" and "unanswerable" as separate properties of a turn. Distinguish only the labels that select a different retrieval path or response behaviour.

### Cited Findings
- Adaptive-RAG uses three complexity classes: A (no retrieval), B (single-step retrieval), C (multi-step retrieval). — [Jeong et al.](https://arxiv.org/html/2403.14403v2)
- A 2026 RAGRouter-Bench baseline study uses `single_hop`, `multi_hop`, `summary` (label shares 52.9% / 17.1% / 30.0%). Its type-to-retrieval-paradigm mapping is a literature-motivated simplification used only for cost estimates. — [Lightweight Query Routing for Adaptive RAG](https://arxiv.org/pdf/2604.03455)
- Microsoft GraphRAG: local search is for questions about specific entities (graph data plus raw text chunks); global search is for whole-dataset questions (map-reduce over all community reports, resource-intensive); DRIFT is local search widened with community information; basic search is plain top-k vector RAG, offered mainly for comparison. — [GraphRAG query overview](https://microsoft.github.io/graphrag/query/overview)
- MTRAG-UN separates unanswerable, underspecified (no single clear intent; ideal reply asks for details or lists interpretations), non-standalone (needs earlier turns) and clarification ("unclear response": user doesn't understand or disagrees with the answer) turns, plus ordinary follow-ups. — [MTRAG-UN](https://arxiv.org/html/2602.23184v1)
- In MTRAG-UN, non-standalone questions needing rewrite are 45.7% (17.7% in the earlier MTRAG); clarification questions are 15% of tasks. These are shares in a deliberately challenge-weighted benchmark, not natural traffic. — [MTRAG-UN](https://arxiv.org/html/2602.23184v1)
- Query rewriting beat last-turn-only retrieval in every case. With the Elser retriever, Recall@5 on non-standalone questions rose from 0.39 to 0.52; standalone from 0.40 to 0.46. The best rewriter was an LLM (GPT-OSS 20B). — [MTRAG-UN](https://arxiv.org/html/2602.23184v1)
- Models scored consistently low on underspecified questions because they answer an assumed interpretation. — [MTRAG-UN](https://arxiv.org/html/2602.23184v1)

### Inferences
(My design proposal, not taken from any one source.)
- Use separate heads or stages, not one flat list:
  1. **Gate**: `chit_chat` (no retrieval, canned reply), `app_help` (answer from app docs), `knowledge_query`. Use `out_of_scope` as a reject outcome (see Q3).
  2. **Retrieval route** (knowledge queries only): `lookup` (entity-local), `multi_hop/relationship` (graph traversal, more hops), `global_summary` (community summaries), `aggregate/list/count` (structured graph query; top-k retrieval cannot count reliably).
  3. **Orthogonal flags**: `needs_history` (follow-up: rewrite first), `underspecified` (ask), `comparison` (retrieve per entity), `temporal` (date filter/sort). A question can be a temporal comparison follow-up, so flags avoid a combinatorial label set.
- Merge `comparison` and `temporal` into a route unless the app actually has distinct code for them.
- `unanswerable` is a property of the corpus, not of the query text. Decide it after retrieval (weak evidence → abstain), not in the intent classifier.
- Without an LLM, follow-up handling has to be heuristic (pronouns, ellipsis, very short turns, "and what about…", carry over last-turn entities from the graph). The rewrite evidence above comes from LLM rewriters and should not be assumed to transfer to heuristics.
- `user disagrees / didn't understand` is worth a rule: rephrase or show sources rather than run a fresh retrieval on "that's wrong".

### Gaps
- No source fetched that validates a count/list, comparison, temporal or app-help class for RAG routing; those come from the task brief and my judgement.
- No measured accuracy for heuristic (non-LLM) follow-up detection or rewriting was found.

## Q2. Rules vs embedding prototypes vs SetFit vs LLM classifiers: accuracy, latency, data needs

### Takeaway
On small query-type tasks, simple lexical models (TF-IDF+SVM) can beat MiniLM embeddings. In few-shot intent detection, LLMs are more accurate than SetFit but tens of times slower. A cascade (cheap classifier first, LLM only when uncertain) recovers much of the gap.

### Cited Findings
- RAGRouter-Bench baseline (7,727 queries, 3 classes, 5-fold CV): TF-IDF+SVM accuracy 93.2%, macro-F1 0.928; MiniLM+SVM 90.3% / 0.897; 23 hand-crafted structural features+MLP 80.3% / 0.788; majority-class 52.9% / 0.231. The paper reports no latency and does not test rule or LLM classifiers. — [arXiv 2604.03455](https://arxiv.org/pdf/2604.03455)
- Same study: hardest domain medical (macro-F1 0.803 with TF-IDF+SVM), easiest legal (0.967); out-of-distribution generalisation is untested. — [arXiv 2604.03455](https://arxiv.org/pdf/2604.03455)
- Adaptive-RAG's T5-Large (770M) complexity classifier, trained on automatically generated labels, reached only 54.52% accuracy (A 30.52%, B 66.28%, C 65.45%); 60M and 223M variants performed about the same. — [Adaptive-RAG](https://arxiv.org/html/2403.14403v2)
- Despite that, routing paid off: with GPT-3.5, F1 50.91 / Acc 48.97 at relative time 1.46, vs always multi-step F1 50.87 / Acc 49.70 at 3.33. Per-query times: no retrieval 0.35 s, single-step 3.08 s, multi-step 27.18 s. — [Adaptive-RAG](https://arxiv.org/html/2403.14403v2)
- Intent-detection study, average over six datasets (F1 / p50 latency): Claude 3 Haiku 0.736 / 1.697 s; Mistral Large 0.735 / 3.565 s; Claude 3 Sonnet 0.711 / 4.592 s; SetFit with negative augmentation 0.658 / 0.030 s; SetFit baseline 0.600 / 0.030 s. The models are 2024-era. — [Intent Detection in the Age of LLMs](https://arxiv.org/html/2410.01627v1)
- Hybrid (SetFit+negative augmentation, escalating uncertain queries to an LLM): average F1 0.697 vs 0.736 (Haiku alone) and 0.701 vs 0.735 (Mistral Large alone), at roughly half or less of the latency. The abstract says "within 2%"; the table averages as extracted differ by about 3-4 points, so quote the table. — [arXiv 2410.01627](https://arxiv.org/html/2410.01627v1)
- CLINC150 (150 intents, OOS trained as a class, Full / Small=50 per intent), in-scope accuracy: BERT 96.9 / 96.4, MLP 93.5 / 91.5, Rasa 91.5 / 88.9, SVM 91.0 / 89.6, FastText 89.0 / 84.5. — [Larson et al., EMNLP 2019](https://arxiv.org/pdf/1909.02027)
- Semantic router: each route is a set of example utterances plus a score threshold; below all thresholds it returns None. — [Aurelio docs](https://docs.aurelio.ai/docs/semantic-router/user-guide/features/threshold-optimization)
- In its docs example, default 0.5 thresholds scored 34.85% on a roughly 50-example set including None cases; `fit()` moved thresholds to about 0.05-0.32 and accuracy to 89.39%. Best thresholds depend on the encoder. — [Aurelio docs](https://docs.aurelio.ai/semantic-router/user-guide/features/threshold-optimization.md)

### Inferences
- Recommended no-LLM stack: (1) high-precision rules (greetings, help commands, "how many/list all", "summarise/overall themes", anaphora); (2) on MiniLM embeddings, compare nearest-centroid, kNN over utterances and logistic regression/linear SVM; also keep a TF-IDF+linear baseline, since it won in the one routing study; (3) per-class thresholds; (4) safe default route. With an LLM: call it only for low-confidence cases.
- Never hard-code a similarity threshold such as 0.5; fit it for the chosen MiniLM model.
- The docs example does not establish that the 89.39% was measured on data separate from the data used to fit; treat it as an illustration, not a benchmark.
- Default-on-doubt should be the ordinary local/hybrid retrieval path: it is moderately cheap and degrades more gracefully than "no retrieval" or an expensive global pass.

### Gaps
- No primary measurement of MiniLM CPU latency on the user's hardware; must be benchmarked locally, not quoted.
- No head-to-head of rules vs nearest-centroid vs SetFit on the same RAG-routing data was found.
- SetFit's original paper (arXiv 2209.11055) and Banking77 results were not fetched; no Banking77 numbers are reported here. RouterBench was not researched (it concerns model cost/quality routing rather than intent).

## Q3. Out-of-scope detection, thresholds, calibration and clarification

### Takeaway
Out-of-scope (OOS) detection is much weaker than in-scope classification across classical models, BERT and LLMs. Thresholds must be fitted on data containing negative examples, and uncertain cases need an explicit fallback or a question.

### Cited Findings
- CLINC150 defines three methods: `oos-train` (extra class), `oos-threshold` (reject if top probability is below a threshold chosen on validation with OOS treated as its own intent), `oos-binary` (in/out first, then intent). — [Larson et al.](https://arxiv.org/pdf/1909.02027)
- OOS recall with `oos-train` (Full / Small): BERT 40.3 / 40.9, MLP 47.4 / 52.2, Rasa 45.3 / 55.0, DialogFlow 14.0 / 14.1, SVM 14.5 / 18.6, FastText 9.7 / 23.2 — while in-scope accuracy was mostly around 90% or higher. — [Larson et al.](https://arxiv.org/pdf/1909.02027)
- Average OOS recall: SetFit baseline 0.378, SetFit+negative augmentation 0.489, Claude 3 Haiku 0.601, Mistral Large 0.641. LLM OOS discrimination degrades more than SetFit's as label count and scope grow. — [arXiv 2410.01627](https://arxiv.org/html/2410.01627v1)
- A two-step method using Mistral-7B internal representations raised OOS recall (e.g. 0.376 → 0.782 on one dataset) but lowered in-scope accuracy there (0.863 → 0.736), with about 300 ms extra latency on a V100. — [arXiv 2410.01627](https://arxiv.org/html/2410.01627v1)
- The semantic-router docs add None-labelled examples so threshold fitting does not push thresholds too low. — [Aurelio docs](https://docs.aurelio.ai/semantic-router/user-guide/features/threshold-optimization.md)

### Inferences
- In a GraphRAG app "out of scope" mostly means "the corpus can't answer", which changes whenever the corpus changes. Use retrieval evidence (top similarity, entity-link hits) as a second OOS signal rather than relying on the intent classifier alone.
- Use two signals for uncertainty: absolute top score (OOS) and margin between top two (ambiguity). Suggested actions: high score and margin → route; high score, low margin between routes → take the route that covers both, or offer two choices; low score → safe default retrieval, then abstain if evidence is weak; missing referent with no usable history → ask a specific question.
- Do not call cosine similarity or softmax output a probability. If a confidence is shown or used for LLM escalation, fit a calibrator (temperature or Platt scaling) on held-out data and check a reliability curve.
- Limit clarification to one question per turn and only when interpretations lead to materially different answers; otherwise answer and state the assumption.
- Hand-write hard negatives (near-domain but unanswerable), not only obviously unrelated ones.

### Gaps
- I did not fetch a primary calibration source (e.g. Guo et al. 2017) or a study of clarification-question policy; the calibration and clarification advice above is uncited engineering judgement.
- Embedding-distance OOS methods (kNN, Mahalanobis; e.g. [arXiv 2609.00961](https://arxiv.org/pdf/2609.00961), [DROID](https://arxiv.org/html/2510.14110v1)) appeared in search but were not read.

## Q4. Evaluating the classifier with a small dataset

### Takeaway
Report macro-F1, per-class and OOS recall, a confusion matrix and baselines, then check that routing actually improves answers and cost. Classifier accuracy and downstream value can diverge in both directions.

### Cited Findings
- RAGRouter-Bench: the majority-class baseline (macro-F1 0.231) saved 60.0% of tokens vs 35.2% for perfect labels, because savings ignore answer quality. Macro-F1 exposed what 52.9% accuracy hid. — [arXiv 2604.03455](https://arxiv.org/pdf/2604.03455)
- Adaptive-RAG improved efficiency with similar quality despite 54.52% classifier accuracy; a gap to an oracle classifier remained. — [Adaptive-RAG](https://arxiv.org/html/2403.14403v2)
- CLINC150 has 22,500 in-scope queries (100 train / 20 val / 30 test per intent) and 1,200 OOS (100 / 100 / 1,000), and reports in-scope accuracy and OOS recall separately. — [Larson et al.](https://arxiv.org/pdf/1909.02027)

### Inferences
- Metrics: macro-F1; per-class precision/recall; OOS recall **and** false-rejection rate of in-scope queries; clarification rate; expensive-route (global) false-positive rate; p50/p95 latency on CPU.
- Baselines: majority class, always-default-route, rules only, TF-IDF+linear.
- Small data: stratified repeated k-fold; split by paraphrase family/template so near-duplicates don't straddle train and test; keep a frozen hand-written test set never used for prototypes or threshold fitting. Report intervals: by my calculation, 80% recall on 30 examples has a 95% interval of roughly ±14 points (normal approximation).
- Downstream: run each test question through predicted route, oracle route and default route; compare citation-grounded answer correctness, latency and tokens. Keep a route only if it beats the default.
- CLINC150 can check that the OOS machinery works, but its assistant-style intents are not this app's routes; do not present CLINC150 scores as app performance.
- Never publish numbers that were not measured on this app.

### Gaps
- No source fetched prescribing a minimum test-set size or evaluation protocol for RAG routers.

## Q5. Failure and security risks

### Takeaway
A classifier that reads user text is attacker-controllable: query-independent strings can force LLM routers to the expensive path. Treat the route as a cost/quality hint, never as an authorisation decision.

### Cited Findings
- "Confounder gadgets" prepended to queries upgraded weak-routed queries to the strong model at about 88-100% in white-box tests on open-source routers, and often 40-100% when transferred black-box. Responses did not get worse, so the harm is mainly cost. — [Rerouting LLM Routers](https://arxiv.org/html/2501.01818)
- Commercial routers were also affected (e.g. Unify upgrade rates 79-91%, about 1.7x cost; NotDiamond 15-21%). — [Rerouting LLM Routers](https://arxiv.org/html/2501.01818)
- Perplexity filtering caught naive gadgets but was evaded by adaptive ones; the authors consider LLM filtering and paraphrasing too expensive. — [Rerouting LLM Routers](https://arxiv.org/html/2501.01818)
- Adaptive-RAG's automatically generated training labels may be wrong (an authors' stated limitation), and harmful inputs/retrieved documents were left unaddressed. — [Adaptive-RAG](https://arxiv.org/html/2403.14403v2)

### Inferences
- Local-only use lowers the threat, but injection can still arrive through pasted text. That study attacks model-cost routers, not intent classifiers; the transfer to this app is by analogy.
- Mitigations: classify only the user's current turn (plus a structured history summary), never retrieved document text; every route enforces the same data access and citation rules; no route grants write/delete/tool actions; cap hops, community reports, tokens and time per query; cap input length; with an LLM classifier, constrain output to an enum, validate it, fall back to the local classifier; log route, scores and threshold for each turn; let the user override the mode.
- Likely ordinary misroutes to test: a global question sent to local search (confidently partial answer); a count question sent to top-k (wrong number); a follow-up treated as standalone (wrong entity); a domain question starting with "hi" classed as chit-chat; negation and multi-intent turns; drift after the corpus changes.
- Show the chosen route and the rewritten query in the UI so that misroutes are visible.

### Gaps
- No study found that measures prompt injection against RAG **intent** routers specifically. [RerouteGuard](https://arxiv.org/abs/2601.21380), a proposed defence for LLM routing, appeared in search but was not read.
