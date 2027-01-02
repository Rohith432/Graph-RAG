# Evaluation

Every number comes from a recorded run in [evaluation/runs/](evaluation/runs). Method and datasets: [evaluation/README.md](evaluation/README.md).
Code was frozen before the held-out runs. Intervals are 95% paired bootstrap; p is a sign-flip test, Holm-adjusted.

**Rerun on 2 January 2027.** Ranking ties used to be broken by random document ids, so results varied slightly between runs. Ids are now
stable and the test split of our corpus was run again, with no tuning in between. Of the figures below only Haiku recall@5 changed
(0.895 before). Both sets are kept: `evaluation/runs/` and `evaluation/runs/recheck/`. The public benchmarks were not rerun.

## Short version

- **Finding evidence: the graph helps.** On public multi-hop questions nobody tuned on, all needed passages were in the top 5 far more often.
- **Answering: depends on extraction and on the writer.** With LLM-quality extraction the graph improves answers. The offline
  writer is weak on hard questions and mostly declines.

## 1. Retrieval on reserved public questions (offline extraction)

`auto` uses the graph; `hybrid` is keyword + vector search without it. 60 questions per row.

| Dataset, seed | Recall@5 hybrid | auto | Difference | p | All evidence in top 5, hybrid | auto |
|---|---|---|---|---|---|---|
| HotpotQA, 7 | 0.825 | **0.917** | +0.092 (0.042 to 0.142) | 0.002 | 0.667 | **0.850** |
| HotpotQA, 13 | 0.817 | **0.942** | +0.125 (0.067 to 0.183) | 0.001 | 0.650 | **0.883** |
| MuSiQue, 7 | 0.551 | 0.586 | +0.035 (-0.014 to 0.086) | 0.42 | 0.167 | 0.267 |
| MuSiQue, 13 | 0.501 | 0.574 | +0.072 (0.003 to 0.144) | 0.12 | 0.083 | **0.267** |

Small samples of each dataset with their own small passage pools, so these are not comparable with published scores.
On MuSiQue, plain vector search matches `auto` closely (0.582 vs 0.586 and 0.543 vs 0.574 recall@5).

## 2. Our corpus, held-out test split (24 documents, 60 questions, 51 answerable)

Extraction source is the only thing that changes between columns. "Claude" columns replay outputs recorded from Claude agents,
not provider API calls. Answers always come from the offline writer.

| | Offline rules | Claude Haiku | Claude Sonnet |
|---|---|---|---|
| Entity F1 (name and type) | 0.729 | 0.920 | 0.900 |
| Relationship precision / recall | 1.000 / 0.190 | 0.965 / 0.363 | 0.951 / 0.602 |
| Entity merging, B-cubed F1 | 0.899 | 0.965 | 0.949 |
| Recall@5, hybrid → auto | 0.835 → 0.905 | 0.835 → 0.886 | 0.835 → 0.905 |
| Answer contains the gold answer, hybrid → auto | 0.248 → 0.293 | 0.248 → 0.306 | 0.248 → **0.391** |
| Evidence covered by the answer, hybrid → auto | 0.265 → 0.333 | 0.265 → 0.356 | 0.265 → **0.449** (p = 0.011) |
| Two-hop questions answered (12) | 0.250 → 0.417 | 0.250 → 0.333 | 0.250 → 0.500 |

Recall@5 gains here are consistent but not significant at this size (p = 0.29 to 0.49). The Sonnet answer gain is +0.144
(0.026 to 0.268), p = 0.039 before and 0.116 after adjustment. Keyword search alone is strong on this corpus (0.866).

## 3. Conversations and intent (held-out, run once on 2 January 2027)

200 single messages, and 16 conversations with 100 turns. Development scores were much better than these: the features
generalise only partly to new wording.

**Follow-up questions** (80 answerable turns). "Raw" searches the message as typed; "ideal" searches a hand-written full question.

| | Raw | App | Ideal |
|---|---|---|---|
| Recall@5, offline extraction | 0.637 | 0.706 | 0.856 |
| Recall@5, Claude Sonnet extraction | 0.644 | **0.744** (p = 0.043) | 0.869 |
| Answer contains the gold answer, offline | 0.327 | 0.265 (not significant) | 0.446 |

- Without an LLM the rewrite helps search but **does not improve answers**; the app declines more often (0.55 vs 0.34).
- It carried over 30% of the names it should have, and 76% of those it carried were right.
- It asked back 6 times; 3 of the 5 needed cases were covered.
- List questions: 10% of the expected items found. Counts: 3 of 10 right.

**Intent** (macro F1, majority baseline in brackets): kind of message 0.66 (0.11), search route 0.65 (0.13), depends on history 0.92 (0.46).
No real question was mistaken for a command (126 of 126). Commands in unusual words are often missed and treated as questions:
found were 5 of 12 "remember", 3 of 11 "forget", 8 of 16 help requests. The page has buttons for deleting.

**Isolation:** 0 changes, names, facts or turns crossed between users in 75 attempts.

The LLM versions of intent and rewriting exist but have not been run with a real provider.
Section 2 was rerun on the new code: retrieval, relationship and merging scores are the same within 0.006. With Sonnet extraction the
answer gain over hybrid is now +0.163 (0.059 to 0.281), p = 0.035, because the hybrid baseline fell from 0.248 to 0.228.

## 4. Integrity checks (test split)

| Check | Result |
|---|---|
| Facts with a verifiable quote | 100% |
| Quotes in `auto` answers found in the returned evidence | 100% |
| Restricted documents leaking to a reader without access | 0 |
| Rumours stored as facts | 0 of 2 |
| Planted false claims stored as facts (dev) | 0 of 2 |
| Unanswerable questions declined (9) | 8 offline and Sonnet, 9 Haiku |

## 5. What is weak

- **The offline writer declines too often**: 41 to 47% of answerable questions on our corpus, 65 to 85% on public ones. On public questions
  its answers contain the gold answer 13 to 18% (HotpotQA) and 3% (MuSiQue) of the time. Use an LLM provider for real answering.
- **Offline relationship recall is 19%** on unseen documents (43% on the dev documents it was tuned on).
- **Denied facts** are mostly missed: recall 0.07 to 0.33.
- Three-hop questions: 0.33 or below.

## 6. Limits of this evaluation

- Gold labels were written and re-checked by a language model; **no human has verified them**.
- Answer scores are text matches, not judged correctness. Faithfulness and relevancy need a judge model and were not measured.
- No live LLM provider was called: no token, cost or LLM answer-quality figures exist.
- Dev and test questions share documents. Extraction for the Claude columns was done in batches, not one call per passage.
- The entity-merging work accidentally saw three gold cluster rows that span test documents (disclosed by the agent).

## 7. Speed (2 CPUs, 8 GB, no GPU)

| Documents | 24 | 250 | 1000 |
|---|---|---|---|
| Full index, s | 6.0 | 13.8 | 55 |
| Update one document, ms | 60 | 110 | 320 |
| Question (`auto`), p50 / p95 ms, first time | 21 / 42 | 21 / 43 | 29 / 69 |
| Same question again, p50 ms | 0.6 | 0.6 | 0.6 |
| Peak memory, MB | 601 | 591 | 657 |

The larger sets are short public passages. In a batch of new files the graph is refreshed at intervals and at the end, which took the
1000-document index from 236 s (measured on a busier machine) to 55 s. The final graph is the same as adding files one by one.
