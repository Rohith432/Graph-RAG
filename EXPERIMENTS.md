# Experiments

## How the system improved (dev split)

| Step | Change | Effect |
|---|---|---|
| Baseline | First integrated version | Relationship recall 0.09; graph modes *worse* than hybrid (recall@5 0.777 vs 0.811) |
| Offline extraction | Error analysis on dev documents: vocabulary, coreference, boundaries | Relationship recall 0.09 → 0.43 at precision 1.00; entity F1 0.58 → 0.88 |
| Better extraction alone | Claude outputs instead of rules | Graph retrieval **still worse** than hybrid, so extraction was not the only problem |
| Fusion redesign | Keep the top two text hits, add bridge passages, stop ranking weak paths | Recall@5 0.733 → 0.850 |
| Answer writer | Follow relationships, answer type, refuse unknown names | With Sonnet extraction: 0.382 → 0.618 |

| No-key round: extraction, lists, intent, subject rule | More sentence forms, lists from text, quotes must be about the asked thing | First corpus (both splits now practice): relationship recall on the old test split 0.19 → 0.62, list F1 0.93. Suite B, unseen: 0.11 → 0.17, list F1 0.16 → 0.38, answers unchanged at 0.170 |

| Question understanding and answer model | See EVALUATION.md, section 4 | Practice: suite B 8 → 14 of 51 right, everyday questions 13 → 28 of 34 within the round. Suite C, unseen: 15 → 25 of 75 right, wrong 1 → 5 |

The last two rows show how little of a gain on practice documents carries over to new ones.

Dev numbers are tuned and optimistic. Held-out results: [EVALUATION.md](EVALUATION.md).

Logs, including what failed: [retrieval](experiments/retrieval_tuning.json), [generation](experiments/generation_tuning.json), [extraction](experiments/extraction_tuning.json), [lists](experiments/list_tuning.json), [conversations](experiments/conversation_tuning.json).

## Ablations (test split, Claude Sonnet extraction)

| Question | Result |
|---|---|
| Graph on or off | Recall@5 0.905 with, 0.835 without |
| PageRank damping 0.3 to 0.85 | No difference: 0.905 throughout |
| Merging rules vs identical names only | B-cubed F1 0.949 vs 0.904, same precision |
| Leiden vs Louvain | Modularity 0.647 vs 0.641; no practical difference here |
| MiniLM vs hashing vectors (`auto`) | Recall@5 0.905 vs 0.895; recall@10 0.974 vs 0.935 |
| Cache | Re-index 5.3 s → 1.3 s; repeat question 16.3 → 0.6 ms; answers identical |
| Order of passages given to the writer | No effect on the offline writer |
| `local`, `multi_hop`, `auto` | Same ranking quality here. `multi_hop` adds the explained path |

## Store micro-benchmark
20,000 nodes, 80,000 edges: [results](experiments/graph_store_microbench.json), discussed in
[D2](ARCHITECTURE_DECISIONS.md).
