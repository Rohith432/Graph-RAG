# Conversation memory and follow-up question handling for RAG Q&A

## 1. How is contextual query rewriting done, and what do the benchmarks show (incl. rule-based methods)?

### Takeaway
Retrieving on a standalone rewrite of the follow-up beats retrieving on the raw last turn in every benchmark read here. Heuristic history-keyword expansion (no LLM) is a credible, documented baseline; neural rewriting produces text closer to human rewrites.

### Cited Findings
**QReCC**
- 13,598 dialogues, 79,952 questions. Only 9% of questions need no rewrite ("Copy"); 52% need replacement, 38% insertion, 1% removal. — [Anantha et al. 2020](https://arxiv.org/pdf/2010.04898)
- BM25 passage retrieval (test), MRR / R@10(%): original question 0.034 / 6.12; Transformer++ rewriter 0.159 / 26.52; human rewrite 0.199 / 32.78. — [same](https://arxiv.org/pdf/2010.04898)
- Similarity to human rewrites (ROUGE-1 R): AllenAI coreference resolver 67.1%, GPT-2 generator 73.4%, PointerGenerator 80.2%, Transformer++ 89.5%, second human 94.6%. Coreference resolution alone was the weakest rewriter. — [same](https://arxiv.org/pdf/2010.04898)
- End-to-end QA F1: original 9.07, Transformer++ 19.10, human 21.82. — [same](https://arxiv.org/pdf/2010.04898)

**TREC CAsT 2019, heuristic vs neural** (Lin et al. 2020)
- HQE (Historical Query Expansion) is a non-parametric heuristic: extracts topic/subtopic keywords from earlier turns using BM25 scores, estimates whether the current utterance is ambiguous, and appends history keywords if so; a POS-filtered (nouns/adjectives) variant exists. NTR is a T5 rewriter trained on CANARD. — [Lin et al.](https://arxiv.org/pdf/2005.02230v1)
- BM25+BERT pipeline NDCG@3: raw ~0.243, best CAsT 2019 entry ~0.436, manual rewrites ~0.558; HQE and NTR both beat the best entry and sit below manual; fusing HQE+NTR (RRF) ~0.536. — [same](https://arxiv.org/pdf/2005.02230v1)
- Re-ranking only, NDCG@3: raw ~0.276, LSTM ~0.385, HQE(+POS) ~0.505, T5 NTR ~0.554, manual ~0.558. BLEU vs manual rewrites: NTR ~76.2, raw ~60.4, HQE(+POS) ~33.7 (HQE output is a keyword bag, not a readable question). — [same](https://arxiv.org/pdf/2005.02230v1)

**TopiOCQA (topic switching)**
- 3,920 conversations, 50,466 turns, ~13 turns and 4 documents per conversation; 28% of turns need a different document from the previous turn; from about turn 6, users often return to earlier topics. — [Adlakha et al.](https://ar5iv.labs.arxiv.org/html/2110.00768)
- BM25 retrieval Top-20 / Top-100: T5-QReCC rewrites 33.0 / 47.4 vs concatenating all history 22.5 / 35.6. — [same](https://ar5iv.labs.arxiv.org/html/2110.00768)
- Opposite for a DPR dense retriever using history: AllHistory 67.0 / 80.8 vs Rewrites 49.3 / 61.1; QA F1 with FiD 55.8 vs 44.7. The QReCC-trained rewriter struggled with multiple entities (e.g. resolved "he" to the wrong person). — [same](https://ar5iv.labs.arxiv.org/html/2110.00768)

**MTRAG / MTRAG-UN**
- MTRAG: 110 conversations, 842 tasks, avg 7.7 turns, four domains. — [MTRAG](https://arxiv.org/html/2501.03468v1)
- Recall@5, last turn → LLM rewrite: BM25 0.20 → 0.25; BGE-base-1.5 0.30 → 0.37; Elser 0.49 → 0.52. Using the full conversation or several turns as the query "consistently under-performed". — [same](https://arxiv.org/html/2501.03468v1)
- Elser+rewrite R@5: turn 1 0.89 vs later turns 0.47; standalone 0.48 vs non-standalone 0.42. — [same](https://arxiv.org/html/2501.03468v1)
- MTRAG-UN: 666 tasks, six domains; non-standalone questions 45.7% (vs 17.7% in MTRAG); Elser R@5 0.40 last turn → 0.49 rewrite. — [MTRAG-UN](https://arxiv.org/html/2602.23184)

### Inferences
- For a local app: (a) with an LLM, rewrite to a standalone question and use the rewrite for retrieval only; (b) without an LLM, HQE-style expansion: keep entities/noun phrases from recent turns and append them only when the current question looks dependent (pronoun, demonstrative, "what about…", very short, no recognised entity).
- Do not blindly concatenate history into BM25; the TopiOCQA and MTRAG results both argue against it for untrained retrievers. The dense-retriever exception in TopiOCQA involved a DPR retriever in a history-input setting (likely trained that way), so it should not be assumed for an off-the-shelf embedding model.
- A GraphRAG app has an entity vocabulary, so focus tracking can match against graph node names/aliases. This is a design idea; no study read here evaluated it.
- Topic shift rule of thumb: if the new turn names a known entity not in focus and has no anaphor, do not carry old entities over. Keep a short stack of earlier topics because users return to them. Heuristic, untested.
- Rewriting can add errors (wrong antecedent). Show or log the rewritten query, and consider fusing raw and rewritten retrieval results (analogous to the HQE+NTR fusion, which is not the same experiment).

### Gaps
- TREC iKAT and CANARD result tables were not read. TREC CAsT evidence here comes from one participant paper, not track overviews.
- No source read gave accuracy numbers for a topic-shift detector, or a per-switch-type retrieval breakdown.
- No study read compares rule-based resolution against current LLM rewriting.

## 2. What memory designs exist and what is the evidence?

### Takeaway
The one comparison read found long-context (full history) more accurate than Mem0-style fact memory, with fact memory cheaper only after repeated reuse of a long history. For short document-Q&A sessions a recent-turn window plus focus tracking is the proportionate design.

### Cited Findings
- Accuracy (%) Mem0-style memory vs long-context GPT-5-mini: LoCoMo 57.68 vs 92.85; LongMemEval 49.00 vs 82.40; PersonaMem v2 62.48 vs 69.75. Against a long-context GPT-OSS-120B: 81.69, 48.20, 60.50 respectively (memory beat it slightly on the last two). — [arXiv 2603.04814](https://arxiv.org/html/2603.04814)
- Cost at ~101.6k-token contexts: break-even near 10 queries on the same context; at 20 turns memory ~26% cheaper ($0.070 vs $0.095). Authors limit conclusions to flat-typed Mem0 extraction. — [same](https://arxiv.org/html/2603.04814)
- TopiOCQA users return to earlier topics later in a conversation, which a narrow sliding window can miss. — [TopiOCQA](https://ar5iv.labs.arxiv.org/html/2110.00768)

### Inferences
- Layering for a local app: (1) last N turns verbatim; (2) structured focus state (active entities, documents, time period, constraints) that works without an LLM; (3) optional running summary (LLM only); (4) explicit user facts stored separately, user-visible and deletable. Items 1–3 session-scoped.
- The long-context advantage was measured with cloud models on long histories; small local models with limited context windows may behave differently.
- Prefer explicit "remember this" writes over automatic fact extraction: extraction is lossy (above) and widens the poisoning surface (section 4).

### Gaps
- MemGPT/Letta, Zep/Graphiti and Mem0 primary papers/docs were not fetched, so no claims or vendor benchmark numbers for them are reported. Starting points seen in search results but unread: [Zep paper](https://arxiv.org/abs/2501.13956), [Mem0 paper](https://arxiv.org/html/2504.19413v1), [Zep critique of Mem0's claims](https://blog.getzep.com/lies-damn-lies-statistics-is-mem0-really-sota-in-agent-memory/), [third-party LoCoMo audit](https://dev.to/penfieldlabs/we-audited-locomo-64-of-the-answer-key-is-wrong-and-the-judge-accepts-up-to-63-of-intentionally-33lg) (its title alleges answer-key errors; unverified).
- No evidence found/read isolating the accuracy of sliding window vs running summary vs entity tracking.

## 3. How should history interact with retrieval, citations, caching and abstention?

### Takeaway
Use history to understand the question, and fresh retrieval to answer it. Multi-turn settings degrade on unanswerable and underspecified questions, so abstain and clarify need explicit handling.

### Cited Findings
- Best MTRAG retrieval strategy: last turn rewritten into a standalone question, rather than sending the conversation to the retriever. — [MTRAG](https://arxiv.org/html/2501.03468v1)
- All nine tested LLMs scored significantly below reference answers, did worse on later turns than first turns in almost all cases, and dropped sharply on unanswerables; some smaller models looked good only by saying "I don't know" too often. — [MTRAG](https://arxiv.org/html/2501.03468v1)
- MTRAG-UN: underspecified questions score consistently low because models answer an assumed interpretation instead of asking; clarification turns (user confused or disagreeing) score lower than ordinary follow-ups. — [MTRAG-UN](https://arxiv.org/html/2602.23184)
- OWASP: do not automatically re-ingest an agent's own outputs into trusted memory ("bootstrap poisoning"). — [OWASP ASI06](https://genai.owasp.org/agentic-applications-2026/asi06-memory-context-poisoning/)

### Inferences
- Every turn: rewrite → retrieve again under the current user's permissions → answer only from this turn's chunks → cite only this turn's chunk IDs. Prior assistant text may inform reference resolution but must never be indexed, cited, or passed in the evidence block.
- "Explain that more" should re-retrieve the sources cited previously (re-checking they exist and are permitted), not paraphrase the old answer.
- User-supplied facts should be labelled "you told me", kept distinct from document citations; a conflict with documents should be surfaced.
- Caching: key on the standalone rewritten query (never the raw follow-up, whose meaning depends on history) plus user/access-group, index/corpus version, model and prompt version. Invalidate on document update/delete or permission change. Skip caching turns that depend on personal memory.
- If the rewrite cannot resolve a reference (no or several candidates), ask a clarifying question.

### Gaps
- No controlled study read on earlier-answer-as-evidence error propagation, or on semantic caching in multi-turn RAG. Unread leads: [Permission-Aware Answer Caching](https://arxiv.org/pdf/2612.11779), [Multi-Turn Semantic Caching](https://arxiv.org/pdf/2611.01077). The cache rules above are engineering reasoning, not cited results.

## 4. What are the risks and recommended controls?

### Takeaway
Persistent and shared memory is an attack surface reachable through ordinary queries. Isolation per user, provenance, no auto-ingestion of outputs, and expiry are the core controls; content filtering alone is not reliable.

### Cited Findings
- MINJA: an ordinary user, with query access only, poisons a **shared** memory bank; average injection success 98.2%, attack success 76.8% (about 57% to 99% by setting). — [MINJA](https://arxiv.org/html/2503.03704v5)
- The same paper judges embedding-level sanitisation ineffective; prompt-based detection either missed attacks on some agents or had high false positives (34/50 in one EHR case); temporal decay did not stop it; per-user isolation can still be circumvented by identity disguise or account hijacking. — [same](https://arxiv.org/html/2503.03704v5)
- OWASP ASI06 covers summaries, embeddings and RAG stores. Controls: encryption and least privilege; scan memory writes and outputs before committing; isolate sessions and domains; authenticated sources, task-aware access, short retention for sensitive data; provenance and anomaly detection; no auto re-ingestion of own outputs; adversarial testing, snapshots/rollback, per-tenant namespaces, trust scores, quarantine; expire unverified memory; trust- and tenancy-weighted retrieval. — [OWASP ASI06](https://genai.owasp.org/agentic-applications-2026/asi06-memory-context-poisoning/)

### Inferences
- Minimum set: memory keyed by (user_id, session_id) with the filter applied in the data layer; no global learned memory; each entry records source, turn, timestamp, and referenced document IDs/versions; view/delete/clear-all controls; TTL.
- Stale/revoked: store references (chunk/doc IDs) and re-authorise at use time; cascade document deletion to summaries, cached answers and focus entities derived from it. Stored answer text can itself leak revoked content on history display or when fed back to the model, so filter or redact those turns.
- Treat recalled memory as untrusted data in the prompt, never as instructions.

### Gaps
- No primary source read that measures stale-answer or revoked-access leakage from conversation memory, or prescribes retention periods. No legal retention requirements researched.

## 5. How to evaluate multi-turn quality with a small dataset?

### Takeaway
Follow MTRAG's structure at small scale: score rewriting, retrieval and generation separately, and report by turn type (first vs later, standalone vs not, unanswerable, underspecified, topic switch).

### Cited Findings
- MTRAG metrics: retrieval Recall/nDCG@5 and @10; generation RB_alg (harmonic mean of BERT-Recall, BERT-K-Precision, ROUGE-L), an LLM judge (RB_llm, median over judges), RAGAS faithfulness, and an "I don't know" judge (>97% accuracy). Human evaluation used 159 tasks. — [MTRAG](https://arxiv.org/html/2501.03468v1)
- MTRAG-UN task categories: unanswerable, underspecified, non-standalone, unclear-response; its added underspecified metric was 96.2% accurate on 80 samples. — [MTRAG-UN](https://arxiv.org/html/2602.23184)

### Inferences
- Starter set: roughly 15–25 hand-written conversations of 5–8 turns (~100–150 turns) on the app's own corpus, each turn with a gold standalone rewrite, gold chunk IDs, and a type label. Size is a practical judgement, not a sourced standard.
- Compare, paired on the same turns: raw last turn, concatenated history, heuristic expansion, LLM rewrite, gold rewrite (upper bound). Report raw counts; small slices are noisy, so avoid reading small differences.
- Deterministic tests, runnable without an LLM: user A's facts never appear for user B; deleted/revoked documents never resurface via memory or cache; citations only from current-turn retrieval; planted instructions in memory have no effect; topic switch drops old entities; "forget" really deletes.

### Gaps
- No source read on statistical power or recommended minimum size for multi-turn evaluation sets.

### Research limits
- 17 web calls (slightly over the ~15 cap). Some pages were read partially (MTRAG first 100k of 237k characters; its generation table was garbled) and via summarising fetch, some from stored copies; verify key figures against the PDFs before quoting them externally.
