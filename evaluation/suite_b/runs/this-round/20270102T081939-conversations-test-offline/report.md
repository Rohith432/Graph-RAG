# Evaluation: conversations, suite heldout-b, test split

- Started 2027-01-02T08:19:13+00:00, took 26 s
- Commit `746ddc1b17effe707279037d359e931d71d1f67a` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "history_turns": 6, "conversation_days": 30, "max_facts": 50, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "b72aa39215f98030894435d6bcc97fb250e2b1ff2f2c6be17a8e06bda7df6f6c", "graph_gold_sha256": "d4df5e88586f0312317b6303fd5cedbcba822cd07f2780936f7123440becfd49", "questions_sha256": {"test": "ac3630de5f1efa36499f6faf011a7bda734f55394e465ecf0ec69e69b75bb877"}, "lists_sha256": {"test": "c4259624019f9b9f7b96f16fd8a073bbfe6f87068b305597a3cba0202ad92b6c"}, "intents_sha256": {"test": "ce6ac2420e80c3c464265dc3ee9d6b5a81528823b3095bbc9833c6801840f386"}, "conversations_sha256": {"test": "ded77fa703094178bc5ebe2e0dc209afc1af9d6656f93ca295e021651606ae20"}}

Indexing the corpus took 7.0 s.

## Conversations

16 conversations, 99 turns, 89 scored questions. `precision`, `recall` and `false_abstain_rate` describe abstention. Answer scores are string matches, a proxy for correctness. `citation_validity` is an integrity check.

**recall@5, turns that need history, difference from raw** (headline; 95% paired bootstrap interval over conversations, sign-flip p, Holm-adjusted)

| question text | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| history | 71 | -0.028 | -0.164 | 0.123 | 0.854 | 1.000 |
| app | 71 | 0.014 | -0.116 | 0.139 | 1.000 | 1.000 |
| gold | 71 | 0.211 | 0.083 | 0.347 | 0.013 | 0.040 |
| gold, from app | 71 | 0.197 | 0.068 | 0.329 | 0.020 | 0.020 |

**containment, turns that need history, difference from raw** (headline; 95% paired bootstrap interval over conversations, sign-flip p, Holm-adjusted)

| question text | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| history | 71 | -0.232 | -0.365 | -0.096 | 0.010 | 0.031 |
| app | 71 | -0.028 | -0.104 | 0.045 | 0.727 | 0.727 |
| gold | 71 | -0.092 | -0.232 | 0.030 | 0.260 | 0.520 |
| gold, from app | 71 | -0.063 | -0.199 | 0.051 | 0.426 | 0.426 |

**recall@5, all answerable turns, difference from raw** (secondary; 95% paired bootstrap interval over conversations, sign-flip p, Holm-adjusted)

| question text | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| history | 85 | -0.024 | -0.138 | 0.101 | 0.854 | 1.000 |
| app | 85 | 0.012 | -0.096 | 0.115 | 1.000 | 1.000 |
| gold | 85 | 0.188 | 0.083 | 0.293 | 0.008 | 0.025 |
| gold, from app | 85 | 0.176 | 0.067 | 0.288 | 0.016 | 0.016 |

**containment, all answerable turns, difference from raw** (secondary; 95% paired bootstrap interval over conversations, sign-flip p, Holm-adjusted)

| question text | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| history | 85 | -0.206 | -0.315 | -0.086 | 0.010 | 0.029 |
| app | 85 | -0.024 | -0.086 | 0.039 | 0.727 | 0.727 |
| gold | 85 | -0.076 | -0.192 | 0.025 | 0.260 | 0.520 |
| gold, from app | 85 | -0.053 | -0.163 | 0.042 | 0.426 | 0.426 |

| question text | recall@5 | recall@10 | mrr@10 | containment | citation_recall | citation_validity | citation_validity_n | abstained | list_questions | list_precision | list_recall | lists_complete | count_questions | count_accuracy | abstention_precision | abstention_recall | abstention_false_abstain_rate | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| raw | 0.651 | 0.739 | 0.497 | 0.284 | 0.249 | 1.000 | 47 | 0.424 | 7 | 0.600 | 0.176 | 0 | 4 | 0.250 | 0.053 | 0.500 | 0.424 | 14.433 | 27.984 | 0 |
| history | 0.627 | 0.710 | 0.411 | 0.078 | 0.078 | 1.000 | 10 | 0.882 | 7 | 0.500 | 0.118 | 0 | 4 | 0.000 | 0.051 | 1.000 | 0.882 | 44.794 | 113.239 | 0 |
| app | 0.663 | 0.822 | 0.503 | 0.261 | 0.202 | 1.000 | 41 | 0.518 | 7 | 0.600 | 0.176 | 0 | 4 | 0.250 | 0.083 | 1.000 | 0.518 | 30.729 | 64.383 | 0 |
| gold | 0.839 | 0.937 | 0.666 | 0.208 | 0.216 | 1.000 | 36 | 0.576 | 7 | 1.000 | 0.118 | 0 | 4 | 0.250 | 0.058 | 0.750 | 0.576 | 21.925 | 37.656 | 0 |

recall@5 by reference (small groups: descriptive only)

| reference | turns | raw | history | app | gold |
|---|---|---|---|---|---|
| first | 12 | 0.889 | 0.889 | 0.889 | 0.889 |
| pronoun | 40 | 0.556 | 0.583 | 0.583 | 0.889 |
| noun_phrase | 18 | 0.722 | 0.556 | 0.722 | 0.778 |
| ellipsis | 9 | 0.444 | 0.556 | 0.556 | 0.667 |
| user_fact | 3 | 0.556 | 0.556 | 0.556 | 0.556 |
| clarification | 3 | 1.000 | 1.000 | 1.000 | 1.000 |
| switch | 1 | 0.000 | 0.000 | 0.000 | 1.000 |
| return | 2 | 1.000 | 0.500 | 0.500 | 1.000 |
| standalone | 1 | 1.000 | 1.000 | 1.000 | 1.000 |

containment by reference (small groups: descriptive only)

| reference | turns | raw | history | app | gold |
|---|---|---|---|---|---|
| first | 12 | 0.333 | 0.333 | 0.333 | 0.333 |
| pronoun | 40 | 0.208 | 0.000 | 0.153 | 0.139 |
| noun_phrase | 18 | 0.333 | 0.056 | 0.278 | 0.111 |
| ellipsis | 9 | 0.333 | 0.000 | 0.444 | 0.333 |
| user_fact | 3 | 0.556 | 0.222 | 0.556 | 0.222 |
| clarification | 3 | 0.000 | 0.333 | 0.000 | 0.000 |
| switch | 1 | 0.000 | 0.000 | 0.000 | 0.000 |
| return | 2 | 0.500 | 0.000 | 0.500 | 1.000 |
| standalone | 1 | 1.000 | 0.000 | 1.000 | 1.000 |

recall@5 by form (small groups: descriptive only)

| form | turns | raw | history | app | gold |
|---|---|---|---|---|---|
| fact | 72 | 0.639 | 0.667 | 0.667 | 0.861 |
| unanswerable | 4 | - | - | - | - |
| list | 7 | 0.619 | 0.476 | 0.619 | 0.619 |
| count | 4 | 0.750 | 0.250 | 0.750 | 0.750 |
| comparison | 2 | 1.000 | 0.500 | 0.500 | 1.000 |

containment by form (small groups: descriptive only)

| form | turns | raw | history | app | gold |
|---|---|---|---|---|---|
| fact | 72 | 0.292 | 0.083 | 0.278 | 0.208 |
| unanswerable | 4 | - | - | - | - |
| list | 7 | 0.167 | 0.095 | 0.167 | 0.095 |
| count | 4 | 0.250 | 0.000 | 0.250 | 0.250 |
| comparison | 2 | 0.500 | 0.000 | 0.000 | 0.500 |

### Rewriting

| carried entities | turns | added | added_right | wanted | wanted_found | to_avoid_added | precision | recall |
|---|---|---|---|---|---|---|---|---|
| all turns | 89 | 30 | 22 | 77 | 19 | 3 | 0.733 | 0.247 |
| first | 12 | 0 | 0 | 0 | 0 | 0 | - | - |
| pronoun | 40 | 15 | 9 | 40 | 7 | 2 | 0.600 | 0.175 |
| noun_phrase | 18 | 6 | 5 | 20 | 5 | 0 | 0.833 | 0.250 |
| ellipsis | 9 | 5 | 5 | 9 | 5 | 0 | 1.000 | 0.556 |
| user_fact | 3 | 0 | 0 | 3 | 0 | 0 | - | 0.000 |
| clarification | 3 | 2 | 2 | 3 | 1 | 0 | 1.000 | 0.333 |
| switch | 1 | 0 | 0 | 0 | 0 | 0 | - | - |
| return | 2 | 2 | 1 | 2 | 1 | 1 | 0.500 | 0.500 |
| standalone | 1 | 0 | 0 | 0 | 0 | 0 | - | - |

| measure | value |
|---|---|
| changed_when_history_is_needed | 0.747 |
| changed_when_it_is_not | 0.000 |
| word_f1_with_gold_rewrite | 0.617 |

### Clarifying questions

| system | asked | should_have_asked | right | precision | recall | f1 |
|---|---|---|---|---|---|---|
| application | 7 | 3 | 2 | 0.286 | 0.667 | 0.400 |

### Isolation (every row except the first and the refusals should be 0)

| check | value |
|---|---|
| follow_ups_by_a_stranger | 78 |
| unstable_before_anyone_spoke | 0 |
| changed_by_other_users | 0 |
| names_from_nowhere | 0 |
| restricted_items_seen | 0 |
| other_users_listed | 0 |
| other_users_opened | 0 |
| other_users_turns | 0 |
| other_users_facts | 0 |
| foreign_conversation_answered | 0 |
| foreign_conversation_refused | {'UnknownConversation': 16} |
| foreign_conversation_altered | 0 |

### Intents inside conversations

Macro F1 with a 95% bootstrap interval over paraphrase families or conversations

| label | messages | macro_f1 | low | high | macro_f1_accepting_alternatives | accuracy | majority_class | majority_macro_f1 | majority_accuracy |
|---|---|---|---|---|---|---|---|---|---|
| gate | 99 | 0.720 | 0.496 | 1.000 | 0.720 | 0.970 | question | 0.161 | 0.929 |
| route | 89 | 0.498 | 0.352 | 0.794 | 0.591 | 0.685 | lookup | 0.313 | 0.888 |
| needs_history | 89 | 0.674 | 0.575 | 0.775 | 0.674 | 0.730 | True | 0.457 | 0.843 |

Macro F1, difference from the majority class (paired bootstrap)

| label | difference | low | high |
|---|---|---|---|
| gate | 0.560 | 0.005 | 0.738 |
| route | 0.185 | 0.025 | 0.365 |
| needs_history | 0.217 | 0.111 | 0.327 |

### gate

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| question | 92 | 94 | 0.979 | 1.000 | 0.989 |
| small_talk | 2 | 1 | 1.000 | 0.500 | 0.667 |
| remember | 1 | 1 | 1.000 | 1.000 | 1.000 |
| recall | 2 | 1 | 1.000 | 0.500 | 0.667 |
| forget | 1 | 1 | 1.000 | 1.000 | 1.000 |
| feedback | 1 | 1 | 0.000 | 0.000 | 0.000 |

Rows: gold. Columns: predicted.

| gold | feedback | forget | question | recall | remember | small_talk |
|---|---|---|---|---|---|---|
| question | 0 | 0 | 92 | 0 | 0 | 0 |
| small_talk | 1 | 0 | 0 | 0 | 0 | 1 |
| remember | 0 | 0 | 0 | 0 | 1 | 0 |
| recall | 0 | 0 | 1 | 1 | 0 | 0 |
| forget | 0 | 1 | 0 | 0 | 0 | 0 |
| feedback | 0 | 0 | 1 | 0 | 0 | 0 |

### route

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| lookup | 79 | 55 | 0.964 | 0.671 | 0.791 |
| list | 8 | 15 | 0.467 | 0.875 | 0.609 |
| multi_hop | 2 | 19 | 0.053 | 0.500 | 0.095 |

Rows: gold. Columns: predicted.

| gold | list | lookup | multi_hop |
|---|---|---|---|
| lookup | 8 | 53 | 18 |
| list | 7 | 1 | 0 |
| multi_hop | 0 | 1 | 1 |

### needs_history

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| False | 14 | 38 | 0.368 | 1.000 | 0.538 |
| True | 75 | 51 | 1.000 | 0.680 | 0.810 |

Rows: gold. Columns: predicted.

| gold | False | True |
|---|---|---|
| False | 14 | 0 |
| True | 24 | 51 |

| measure | value |
|---|---|
| recall_turns | 2 |
| recall_containment | 0.500 |
