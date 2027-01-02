# Evaluation

Every number comes from a recorded run in [evaluation/runs/](evaluation/runs) [evaluation/suite_b/runs/](evaluation/suite_b/runs) or [evaluation/suite_c/runs/](evaluation/suite_c/runs). Method and datasets: [evaluation/README.md](evaluation/README.md).
Code was frozen before the held-out runs. Intervals are 95% paired bootstrap; p is a sign-flip test, Holm-adjusted.

**Rerun on 2 January 2027.** Ranking ties used to be broken by random document ids, so results varied slightly between runs. Ids are now
stable and the test split of our corpus was run again, with no tuning in between. Of the figures below only Haiku recall@5 changed
(0.895 before). Both sets are kept: `evaluation/runs/` and `evaluation/runs/recheck/`. The public benchmarks were not rerun.

## Short version

- **Finding evidence: the graph helps.** On public multi-hop questions nobody tuned on, all needed passages were in the top 5 far more often.
- **Answering: depends on extraction and on the writer.** With LLM-quality extraction the graph improves answers. The offline
  writer is weak on hard questions and mostly declines.

- **Without a key, answering is weak on unfamiliar documents.** On the newest unseen set (section 4) the app fully answers 25 of 75 questions
  (15 before this change), is wrong on 5 and declines 45, although search finds most of the evidence. Scores on our first corpus were far
  too optimistic.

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

## 2. Our first corpus, held-out test split, earlier code (24 documents, 60 questions, 51 answerable)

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

## 3. A second, unseen set (suite B, run once on 2 January 2027)

The first corpus had been used up as a test, so one agent wrote a new one and nobody else opened it until the code was frozen (commit
`746ddc1`): 16 documents from other fields (hospital, port, theatre, football club), 60 questions, 30 list and count questions, 220 messages,
16 conversations. "Before" is the released code on the same data with the same scoring. No API key, offline extraction. Nothing was tuned afterwards.
Data and runs: [evaluation/suite_b/](evaluation/suite_b).

| | Before | Now |
|---|---|---|
| Kind of message, macro F1 (chance 0.09) | 0.283 (0.210 to 0.344) | **0.717** (0.640 to 0.780) |
| Search route, macro F1 (chance 0.14) | 0.549 (0.422 to 0.649) | **0.816** (0.726 to 0.890) |
| Lists: precision / recall of items (20 lists, 53 items) | 0.625 / 0.094 | 0.867 / 0.245 |
| Lists complete without a wrong item | 0 of 20 | 2 of 20 |
| Counts right | 0 of 10 | 3 of 10 |
| Relationships: precision / recall | 0.882 / 0.112 | 0.885 / 0.172 |
| Entity F1 (name and type) | 0.592 | 0.647 |
| Recall@5, `auto` (plain hybrid: 0.820) | 0.748 | 0.748 |
| **Answer contains the gold answer, `auto`** | **0.170** | **0.170** |
| Answerable questions declined | 0.706 | 0.706 |
| Unanswerable questions declined | 8 of 9 | 7 of 9 |
| Follow-ups, recall@5: as typed / in the app / ideal wording | 0.616 / 0.569 / 0.804 | 0.651 / 0.663 / 0.839 |
| Follow-ups, answer contains the gold answer: as typed / in the app | 0.280 / 0.180 | 0.284 / 0.261 |
| Restricted passages shown to a reader without access | 0 | 0 |

- **Better:** commands and question types. No real question was taken for a command (94 of 94). Of 21 each, 10 "remember", 11 "forget",
  12 "recall", 12 feedback and 15 help messages were recognised; the released version recognised 0, 0, 5, 2 and 5.
- **Somewhat better, still weak:** lists, counts and relationships.
- **Not better: plain questions.** 8 of 51 fully right, 1 partly, 6 wrong, 36 declined. None of the 18 two- and three-hop questions was answered.
  The wrong ones mostly quote a true sentence about another person, date or rumour.
- **The graph did not help search here.** `auto` is below plain hybrid search, because offline extraction finds too few relationships.
- **Follow-ups:** the app no longer hurts, but resolving "it" or "she" brings no measurable gain over searching the message as typed.

**Isolation:** 0 changes, names, facts or turns crossed between users in 78 attempts.

On the old corpus the same code gets 0.515 and 0.608 for answers. That gap is the cost of tuning on one corpus, and the reason to trust this section
more than section 2 for use without a key.

Earlier held-out results for conversations on the first corpus are in the history of this file and in `evaluation/runs/`.

**Wrong-subject answers.** A hand check found answers that quoted a fact about another company. In a probe of 287 questions over the first
corpus, 27 answers by the released version cited nothing that named the asked subject, 36 after the other changes of this round, and 10 after a
quote had to be about the asked subject. The probe is a rough filter, not a gold set, and the rule was made with it.

## 4. Messy questions on a third unseen set (suite C, run once on 2 January 2027)

Written by an agent that did not see the code, and opened only after the code was frozen (commit `3b0e043`): 16 documents, half of them everyday
how-to texts (farming, repairs, rules), and 90 questions: clean, misspelled, telegraphic, in other words, or chatty. 75 can be answered.
"Before" is the previous version of this branch. No API key. Nothing was tuned afterwards. Data and runs: [evaluation/suite_c/](evaluation/suite_c).

| | Before | Now | Without understanding | Without the answer model |
|---|---|---|---|---|
| Fully right (of 75) | 15 | **25** | 22 | 18 |
| Wrong (of 75) | 1 | 5 | 3 | 3 |
| Declined (of 75) | 59 | 45 | 50 | 54 |
| Unanswerable, declined (of 15) | 14 | 11 | 12 | 14 |
| Median time per question | 13 ms | 117 ms | 37 ms | 16 ms |

Right answers by wording:

| | Clean (21) | Misspelled (13) | Telegraphic (12) | Other words (17) | Chatty (12) |
|---|---|---|---|---|---|
| Before | 8 | 0 | 6 | 0 | 1 |
| Now | 11 | 4 | 5 | 2 | 3 |

- **The gain is real but modest:** +0.133 (0.040 to 0.227), p = 0.012. Most comes from the local answer model (+0.093, 0.013 to 0.187, p = 0.07).
  Repairing and rephrasing adds +0.040 (-0.013 to 0.107), which is not significant at this size; it shows in misspelled questions, 1 to 4 of 13.
- **The price is more wrong answers:** 9 of 90 questions instead of 2. Of the answers given to answerable questions 83% are right, before 94%.
- **Rephrasing does not find more passages.** Evidence in the top 5: 0.787 before, 0.782 now. The published studies say the same about good search.
- Questions in other words than the source remain the weakest: 15 of 17 declined.
- Lists: 0.957 precision, 0.524 recall (before 1.000 and 0.405). Counts 2 of 6, unchanged. Restricted passages shown: 0. Relationships are unchanged
  (precision 0.903, recall 0.233): this change does not touch extraction.
- On our own 34 everyday practice questions the same code gets 28 right. That was the practice set, so it says little.

After this run one fault was fixed that a try by hand had shown: "when to Harvet ..." with a capital was taken for a name. Asked again, 0 of the 90
answers changed.

The path with an API key has only been tested with a stand-in for the provider.

## 5. Integrity checks (first corpus, test split)

| Check | Result |
|---|---|
| Facts with a verifiable quote | 100% |
| Quotes in `auto` answers found in the returned evidence | 100% |
| Restricted documents leaking to a reader without access | 0 |
| Rumours stored as facts | 0 of 2 |
| Planted false claims stored as facts (dev) | 0 of 2 |
| Unanswerable questions declined (9) | 8 offline and Sonnet, 9 Haiku |

## 6. What is weak

- **The offline writer declines too often**: 60% of answerable questions on suite C, 71% on suite B with earlier code, 41 to 47% on the first corpus, 65 to 85% on public ones. On public questions
  its answers contain the gold answer 13 to 18% (HotpotQA) and 3% (MuSiQue) of the time. Use an LLM provider for real answering.
- **Offline relationship recall is 17%** on suite B.
- **Denied facts** are mostly missed: recall 0.07 to 0.33.
- Three-hop questions: 0.33 or below.

## 7. Limits of this evaluation

- Gold labels were written and re-checked by a language model; **no human has verified them**.
- Answer scores are text matches, not judged correctness. Faithfulness and relevancy need a judge model and were not measured.
- No live LLM provider was called: no token, cost or LLM answer-quality figures exist.
- Dev and test questions share documents. Extraction for the Claude columns was done in batches, not one call per passage.
- The entity-merging work accidentally saw three gold cluster rows that span test documents (disclosed by the agent).

## 8. Speed (2 CPUs, 8 GB, no GPU)

| Documents | 24 | 250 | 1000 |
|---|---|---|---|
| Full index, s | 6.0 | 13.8 | 55 |
| Update one document, ms | 60 | 110 | 320 |
| Question (`auto`), p50 / p95 ms, first time | 21 / 42 | 21 / 43 | 29 / 69 |
| Same question again, p50 ms | 0.6 | 0.6 | 0.6 |
| Peak memory, MB | 601 | 591 | 657 |

The larger sets are short public passages. In a batch of new files the graph is refreshed at intervals and at the end, which took the
1000-document index from 236 s (measured on a busier machine) to 55 s. The final graph is the same as adding files one by one.
