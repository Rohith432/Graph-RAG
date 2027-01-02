# LLM query understanding, rewriting and expansion before retrieval

As of 2 January 2027. Pages were read through a summarising fetch tool; recheck exact figures before quoting. "Points" are absolute; "%" changes are relative where marked.

## 1. What measurably helps, and when does it hurt?

### Takeaway
Gains are largest with weak, lexical or untuned retrievers, and on multi-part or vocabulary-mismatched questions. They shrink, vanish or reverse with strong retrievers plus a reranker. Decomposition plus reranking helps multi-hop questions most clearly.

### Cited Findings

**Plain rewriting**
- Rewrite-Retrieve-Read, EM for retrieve-then-read → prompted LLM rewriter → trained rewriter: HotpotQA 30.47 → 32.80 → 34.38; AmbigNQ 45.80 → 46.40 → 47.80; PopQA 43.20 → 46.00 → 45.72. — [Ma et al. 2023](https://arxiv.org/pdf/2305.14283)
- In the same paper, prompted rewriting moved the AmbigNQ BM25 hit rate only 76.4 → 77.5; training took it to 82.2. — [Ma et al. 2023](https://arxiv.org/pdf/2305.14283)
- **Negative:** one-shot, prompt-only rewriting for dense retrieval changed nDCG@10 by -9.0% (relative, p<0.001) on FiQA, +5.1% on TREC-COVID, and +0.3% (not significant) on SciFact. FiQA harm persisted with GPT-4o-mini (-7.7%). — [arXiv 2603.13301](https://arxiv.org/html/2603.13301v1)
- That paper names four failure patterns: terminology drift, context injection, over-specification and over-formalization. The TREC-COVID gain came from moving towards corpus terms ("2019-nCOV" → "COVID-19"). — [arXiv 2603.13301](https://arxiv.org/html/2603.13301v1)

**Hypothetical answers / expansion (HyDE, Query2doc)**
- HyDE vs unsupervised Contriever, nDCG@10: DL19 61.3 vs 44.5; DL20 57.9 vs 42.1 (BM25: 50.6, 48.0). — [Gao et al. 2022](https://arxiv.org/pdf/2212.10496)
- **Negative:** tuned retrievers often beat HyDE. Fine-tuned Contriever wins on DL20 (63.2 vs 57.9), FiQA (32.9 vs 27.3) and DBPedia (41.3 vs 36.8). — [Gao et al. 2022](https://arxiv.org/pdf/2212.10496)
- Query2doc with BM25: nDCG@10 +15.0 on DL19 and +15.2 on DL20. With the stronger E5+KD dense model: only +0.6 and +1.8. — [Wang et al. 2023](https://arxiv.org/pdf/2303.07678)
- **Negative:** on SciFact, Query2doc cost SimLM 2.9 points and E5+KD 2.9. Generated text can contain factual errors. — [Wang et al. 2023](https://arxiv.org/pdf/2303.07678)
- **Negative, broadest study:** across 11 expansion techniques, 12 datasets and 24 retrieval models, retriever strength correlates strongly and negatively with expansion gain. Advice: expand only for weak models or strong domain mismatch. — [Weller et al. 2023](https://arxiv.org/abs/2309.08541)

**Multi-query / RAG-Fusion**
- **Negative:** an enterprise test (115 synthetic questions; hybrid search; one extra rewrite; RRF; cross-encoder reranker) found Hit dropped, e.g. 51.30% → 47.83% and 50.43% → 44.35%. Top-1 also fell with plain RRF. Top-3 rose 2.61 to 4.35 points in the reported gains, none statistically significant (adjusted p ≥ 0.125). — [arXiv 2603.02153](https://arxiv.org/html/2603.02153v1)

**Step-back (retrieve for a more general question as well)**
- PaLM-2L, RAG → step-back + RAG accuracy: TimeQA 57.4 → 68.7; SituatedQA 59.3 → 61.0; MuSiQue 39.6 → 42.8; StrategyQA 84.2 → 86.4. — [Zheng et al. 2023](https://arxiv.org/pdf/2310.06117)

**Decomposition**
- Single-call decomposition (up to 5 sub-questions), MultiHop-RAG MRR@10: naive 0.464; decomposition 0.498; rerank 0.574; both 0.635. HotpotQA F1: 31.3 / 32.3 / 32.9 / 35.0. — [Ammann et al. 2025](https://arxiv.org/html/2507.00355v1)
- **Negative:** decomposition alone lowered HotpotQA supporting-fact EM (18.4 → 17.0). The model produced exactly five sub-questions for 98.6% of HotpotQA queries although 67.4% need only two facts. — [Ammann et al. 2025](https://arxiv.org/html/2507.00355v1)
- IRCoT (interleaves retrieval with reasoning) vs one-step retrieval, GPT-3: recall +11.3 to +22.6 points; F1 +7.1 HotpotQA, +13.2 2WikiMultihopQA, +7.1 MuSiQue, **no gain** on IIRC. It needs one LLM call per reasoning sentence. — [Trivedi et al. 2022](https://arxiv.org/pdf/2212.10509)

### Inferences
- With hybrid retrieval plus reranking, treat rewriting as a safety net for bad queries, not a default boost.
- One up-front call cannot replicate IRCoT: later hops depend on facts found earlier. Use a second retrieval round only for such questions.
- Sub-question count should be 0 by default, with "use the fewest needed" and a cap; models fill whatever cap they get.

### Gaps
- Least-to-most, Self-Ask and the original RAG-Fusion paper were not read.
- No study found of one structured call producing all these fields, nor of isolated typo-correction gains in RAG.
- 2603.02153 is one enterprise setup with synthetic queries. 2603.13301 covers three datasets.

## 2. How do production systems do it?

### Takeaway
Azure is the best documented: original plus up to 10 rewrites, or LLM-planned parallel subqueries, always followed by semantic reranking.

### Cited Findings
- **Azure query rewriting (preview):** 1–10 rewrites (docs example: 5); original and rewrites are both searched; semantic ranking is mandatory; if rewriting fails it uses the original only. Docs warn rewrites may lose exact terms, hurting searches for identifiers or product codes. — [Microsoft Learn](https://learn.microsoft.com/en-us/azure/search/semantic-how-to-query-rewrite)
- **Vendor claim:** a fine-tuned small model makes 10 rewrites in 95–167 ms (4–48 tokens), at no extra charge with semantic ranker. — [Microsoft blog](https://techcommunity.microsoft.com/blog/azure-ai-services-blog/-/4302729)
- **Vendor claim:** average NDCG@3 is 71.7 for hybrid + rewriting + reranking vs 71.1 without rewriting (+0.6). By case: text-only +3.5 and +4.0 on two sets; hybrid +1.7 and 0.0; misspellings +2.4; codewords +5.8. — [Microsoft blog](https://techcommunity.microsoft.com/blog/azure-ai-services-blog/-/4302729)
- **Azure agentic retrieval:** an LLM plans subqueries using chat history; they run in parallel, each is semantically reranked, then results are merged. The cost example assumes about three subqueries and gpt-4o-mini. "Minimal" effort skips LLM planning; minimal/low/medium are GA in API 2026-10-01. — [Microsoft Learn](https://learn.microsoft.com/en-us/azure/search/agentic-retrieval-overview)
- **Amazon Bedrock:** query decomposition is an opt-in setting (`queryTransformationConfiguration: QUERY_DECOMPOSITION`) for multi-part or broad questions. No limit, merge method or cost given. — [AWS docs](https://docs.aws.amazon.com/bedrock/latest/userguide/kb-test-config.html)
- **Cost of doing it slowly:** decomposition took 16.7 s/query vs 0.03 s naive in one academic setup. — [Ammann et al. 2025](https://arxiv.org/html/2507.00355v1) One extra rewrite averaged 0.89 s, and RRF 0.012 s, in the enterprise test. — [arXiv 2603.02153](https://arxiv.org/html/2603.02153v1)

### Inferences
- Use a small, fast model; run the original search at once in parallel with the LLM call; on timeout or invalid JSON use the original alone.
- Start at 2–3 alternatives. No source establishes an optimal number.

### Gaps
- OpenAI's retrieval guide (`https://platform.openai.com/docs/guides/retrieval`) was **blocked**: the permission request was not answered. Not retried.
- Vertex AI, Anthropic, LangChain and LlamaIndex were not checked within the 20-call budget. Do not state their defaults from these notes.

## 3. How to prevent drift

### Takeaway
Always search the original, give it the most weight, and rank against it. Entity checks and clarifying questions below are design inferences.

### Cited Findings
- Step-back and Ammann et al. both retrieve for the original question alongside the generated ones. — [Zheng et al. 2023](https://arxiv.org/pdf/2310.06117), [Ammann et al. 2025](https://arxiv.org/html/2507.00355v1)
- Query2doc repeats the original five times before appending generated text for sparse search, so that it is not drowned out. — [Wang et al. 2023](https://arxiv.org/pdf/2303.07678)
- Predicting when to rewrite is hard: a feature gate had AUC of only 0.547–0.612 and did not significantly beat never rewriting. — [arXiv 2603.13301](https://arxiv.org/html/2603.13301v1)

### Inferences
- After the call, check in code that every number, date, unit, identifier, quoted phrase and negation in the original survives in the rewrite, and that no new one appears; drop any variant that fails.
- Names need a softer check because typo fixes change them: accept close spelling matches, ideally to a corpus term.
- Weighted RRF is a reasonable default: original 1.0, rewrites about 0.3–0.5. **These weights are my suggestion, not sourced; tune them.**
- Ask the user only when plausible readings lead to materially different answers and the evidence does not settle it. Otherwise state the assumption.
- Example, "when to Harvet suger cane": corrected "When to harvest sugar cane?"; intent: timing; answer type: time period or maturity signs; no sub-questions. Do not invent a region.

### Gaps
- Clarifying-question research was not searched.

## 4. Judge against the original or the rewritten question?

### Takeaway
Rank and judge against the original question's meaning. Use sub-questions as a coverage checklist, not a replacement. Evidence on final answers is indirect.

### Cited Findings
- **Strongest evidence:** reranking fused results against the rewrite instead of the original cut Top-1 to as low as 7.83%, vs about 30% for the baseline; original-anchored reranking stayed at 29.57%. — [arXiv 2603.02153](https://arxiv.org/html/2603.02153v1)
- The best decomposition setup scores every passage against the original complex question, not the sub-question that found it. — [Ammann et al. 2025](https://arxiv.org/html/2507.00355v1)
- TREC RAG 2025 scored passages by sub-narratives answered, and answers by fully supported vital nuggets and sub-narrative coverage. The sub-narratives were LLM-drafted, then **edited by humans**. — [TREC 2025 RAG overview](https://arxiv.org/html/2603.09891v1)

### Inferences
- If a rewrite drifts and the judge sees only the rewrite, a wrong answer passes. Give the judge the original first, with the rewrite labelled as an interpretation.
- Exception: a follow-up such as "what about the second one?" cannot be judged alone. Supply the original plus conversation history, or plus the standalone rewrite.

### Gaps
- No direct comparison of final-answer judging against original vs rewritten questions was found.

## Design summary (inference from the above)

| Field | Use | Guard |
|---|---|---|
| corrected_question | Search and rerank | List corrections; validate |
| intent, answer_type | Format, routing | Do not filter results on them |
| standalone_question | Follow-ups | Only from history; no new facts |
| alternatives (0–3) | Extra searches | Low weight; corpus wording |
| sub_questions (0–4) | Multi-part only | Default empty; coverage checklist |
| needs_clarification | Rare | One question, or state assumption |

Flow: search original in parallel with the call → validate → search survivors → weighted fusion → rerank against original (or its validated typo correction) → answer → judge against original. Ship only parts that beat an original-only baseline on your own questions.
