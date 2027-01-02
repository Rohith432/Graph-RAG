# Evaluation: conversations, suite heldout-b, test split

- Started 2027-01-02T08:20:22+00:00, took 20 s
- Commit `7cd1880534331b7d714ec24505b8df5de8ee4bf9` with uncommitted changes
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
| history | 71 | -0.028 | -0.173 | 0.132 | 0.866 | 1.000 |
| app | 71 | -0.056 | -0.179 | 0.065 | 0.513 | 1.000 |
| gold | 71 | 0.211 | 0.092 | 0.333 | 0.010 | 0.030 |
| gold, from app | 71 | 0.268 | 0.125 | 0.418 | 0.005 | 0.005 |

**containment, turns that need history, difference from raw** (headline; 95% paired bootstrap interval over conversations, sign-flip p, Holm-adjusted)

| question text | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| history | 71 | -0.232 | -0.359 | -0.111 | 0.006 | 0.018 |
| app | 71 | -0.120 | -0.208 | -0.042 | 0.031 | 0.062 |
| gold | 71 | -0.106 | -0.239 | 0.013 | 0.158 | 0.158 |
| gold, from app | 71 | 0.014 | -0.070 | 0.095 | 1.000 | 1.000 |

**recall@5, all answerable turns, difference from raw** (secondary; 95% paired bootstrap interval over conversations, sign-flip p, Holm-adjusted)

| question text | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| history | 85 | -0.024 | -0.144 | 0.110 | 0.866 | 1.000 |
| app | 85 | -0.047 | -0.148 | 0.053 | 0.513 | 1.000 |
| gold | 85 | 0.188 | 0.091 | 0.284 | 0.006 | 0.019 |
| gold, from app | 85 | 0.235 | 0.114 | 0.361 | 0.005 | 0.005 |

**containment, all answerable turns, difference from raw** (secondary; 95% paired bootstrap interval over conversations, sign-flip p, Holm-adjusted)

| question text | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| history | 85 | -0.206 | -0.310 | -0.099 | 0.006 | 0.018 |
| app | 85 | -0.100 | -0.171 | -0.036 | 0.031 | 0.062 |
| gold | 85 | -0.088 | -0.196 | 0.011 | 0.158 | 0.158 |
| gold, from app | 85 | 0.012 | -0.059 | 0.080 | 1.000 | 1.000 |

| question text | recall@5 | recall@10 | mrr@10 | containment | citation_recall | citation_validity | citation_validity_n | abstained | list_questions | list_precision | list_recall | lists_complete | count_questions | count_accuracy | abstention_precision | abstention_recall | abstention_false_abstain_rate | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| raw | 0.616 | 0.786 | 0.503 | 0.280 | 0.257 | 1.000 | 50 | 0.376 | 7 | 0.500 | 0.118 | 0 | 4 | 0.000 | 0.059 | 0.500 | 0.376 | 10.476 | 14.114 | 0 |
| history | 0.592 | 0.733 | 0.389 | 0.075 | 0.075 | 1.000 | 12 | 0.788 | 7 | 0.333 | 0.059 | 0 | 4 | 0.000 | 0.043 | 0.750 | 0.788 | 25.552 | 128.568 | 0 |
| app | 0.569 | 0.722 | 0.482 | 0.180 | 0.157 | 1.000 | 33 | 0.600 | 7 | 0.333 | 0.059 | 0 | 4 | 0.000 | 0.073 | 1.000 | 0.600 | 15.839 | 24.291 | 0 |
| gold | 0.804 | 0.949 | 0.668 | 0.192 | 0.200 | 1.000 | 37 | 0.565 | 7 | 1.000 | 0.059 | 0 | 4 | 0.000 | 0.059 | 0.750 | 0.565 | 13.612 | 18.496 | 0 |

recall@5 by reference (small groups: descriptive only)

| reference | turns | raw | history | app | gold |
|---|---|---|---|---|---|
| first | 12 | 0.722 | 0.722 | 0.722 | 0.722 |
| pronoun | 40 | 0.528 | 0.667 | 0.417 | 0.861 |
| noun_phrase | 18 | 0.722 | 0.556 | 0.722 | 0.778 |
| ellipsis | 9 | 0.444 | 0.333 | 0.444 | 0.667 |
| user_fact | 3 | 0.556 | 0.556 | 0.556 | 0.556 |
| clarification | 3 | 1.000 | 0.333 | 1.000 | 1.000 |
| switch | 1 | 0.000 | 0.000 | 0.000 | 1.000 |
| return | 2 | 1.000 | 0.500 | 1.000 | 1.000 |
| standalone | 1 | 1.000 | 1.000 | 1.000 | 1.000 |

containment by reference (small groups: descriptive only)

| reference | turns | raw | history | app | gold |
|---|---|---|---|---|---|
| first | 12 | 0.333 | 0.333 | 0.333 | 0.333 |
| pronoun | 40 | 0.236 | 0.000 | 0.083 | 0.111 |
| noun_phrase | 18 | 0.333 | 0.056 | 0.222 | 0.222 |
| ellipsis | 9 | 0.222 | 0.000 | 0.111 | 0.222 |
| user_fact | 3 | 0.444 | 0.111 | 0.444 | 0.111 |
| clarification | 3 | 0.000 | 0.333 | 0.000 | 0.000 |
| switch | 1 | 0.000 | 0.000 | 0.000 | 0.000 |
| return | 2 | 0.500 | 0.000 | 0.500 | 0.500 |
| standalone | 1 | 1.000 | 0.000 | 1.000 | 1.000 |

recall@5 by form (small groups: descriptive only)

| form | turns | raw | history | app | gold |
|---|---|---|---|---|---|
| fact | 72 | 0.611 | 0.639 | 0.556 | 0.833 |
| unanswerable | 4 | - | - | - | - |
| list | 7 | 0.476 | 0.333 | 0.476 | 0.476 |
| count | 4 | 0.750 | 0.250 | 0.750 | 0.750 |
| comparison | 2 | 1.000 | 0.500 | 1.000 | 1.000 |

containment by form (small groups: descriptive only)

| form | turns | raw | history | app | gold |
|---|---|---|---|---|---|
| fact | 72 | 0.306 | 0.083 | 0.181 | 0.208 |
| unanswerable | 4 | - | - | - | - |
| list | 7 | 0.119 | 0.048 | 0.048 | 0.048 |
| count | 4 | 0.000 | 0.000 | 0.000 | 0.000 |
| comparison | 2 | 0.500 | 0.000 | 1.000 | 0.500 |

### Rewriting

| carried entities | turns | added | added_right | wanted | wanted_found | to_avoid_added | precision | recall |
|---|---|---|---|---|---|---|---|---|
| all turns | 89 | 18 | 17 | 77 | 8 | 0 | 0.944 | 0.104 |
| first | 12 | 0 | 0 | 0 | 0 | 0 | - | - |
| pronoun | 40 | 11 | 10 | 40 | 3 | 0 | 0.909 | 0.075 |
| noun_phrase | 18 | 3 | 3 | 20 | 3 | 0 | 1.000 | 0.150 |
| ellipsis | 9 | 2 | 2 | 9 | 2 | 0 | 1.000 | 0.222 |
| user_fact | 3 | 0 | 0 | 3 | 0 | 0 | - | 0.000 |
| clarification | 3 | 2 | 2 | 3 | 0 | 0 | 1.000 | 0.000 |
| switch | 1 | 0 | 0 | 0 | 0 | 0 | - | - |
| return | 2 | 0 | 0 | 2 | 0 | 0 | - | 0.000 |
| standalone | 1 | 0 | 0 | 0 | 0 | 0 | - | - |

| measure | value |
|---|---|
| changed_when_history_is_needed | 0.453 |
| changed_when_it_is_not | 0.000 |
| word_f1_with_gold_rewrite | 0.626 |

### Clarifying questions

| system | asked | should_have_asked | right | precision | recall | f1 |
|---|---|---|---|---|---|---|
| application | 18 | 3 | 0 | 0.000 | 0.000 | 0.000 |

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
| gate | 99 | 0.524 | 0.329 | 0.995 | 0.524 | 0.949 | question | 0.161 | 0.929 |
| route | 89 | 0.527 | 0.396 | 0.915 | 0.800 | 0.854 | lookup | 0.313 | 0.888 |
| needs_history | 89 | 0.654 | 0.562 | 0.741 | 0.654 | 0.708 | True | 0.457 | 0.843 |

Macro F1, difference from the majority class (paired bootstrap)

| label | difference | low | high |
|---|---|---|---|
| gate | 0.364 | 0.003 | 0.605 |
| route | 0.214 | 0.079 | 0.438 |
| needs_history | 0.197 | 0.096 | 0.289 |

### gate

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| question | 92 | 94 | 0.968 | 0.989 | 0.978 |
| small_talk | 2 | 2 | 0.500 | 0.500 | 0.500 |
| remember | 1 | 1 | 1.000 | 1.000 | 1.000 |
| recall | 2 | 1 | 1.000 | 0.500 | 0.667 |
| forget | 1 | 0 | 0.000 | 0.000 | 0.000 |
| feedback | 1 | 0 | 0.000 | 0.000 | 0.000 |

Rows: gold. Columns: predicted.

| gold | app_help | question | recall | remember | small_talk |
|---|---|---|---|---|---|
| question | 1 | 91 | 0 | 0 | 0 |
| small_talk | 0 | 1 | 0 | 0 | 1 |
| remember | 0 | 0 | 0 | 1 | 0 |
| recall | 0 | 1 | 1 | 0 | 0 |
| forget | 0 | 1 | 0 | 0 | 0 |
| feedback | 0 | 0 | 0 | 0 | 1 |

### route

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| lookup | 79 | 74 | 0.946 | 0.886 | 0.915 |
| list | 8 | 10 | 0.600 | 0.750 | 0.667 |
| multi_hop | 2 | 3 | 0.000 | 0.000 | 0.000 |

Rows: gold. Columns: predicted.

| gold | list | lookup | multi_hop | none | overview |
|---|---|---|---|---|---|
| lookup | 4 | 70 | 3 | 1 | 1 |
| list | 6 | 2 | 0 | 0 | 0 |
| multi_hop | 0 | 2 | 0 | 0 | 0 |

### needs_history

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| False | 14 | 40 | 0.350 | 1.000 | 0.519 |
| True | 75 | 49 | 1.000 | 0.653 | 0.790 |

Rows: gold. Columns: predicted.

| gold | False | True |
|---|---|---|
| False | 14 | 0 |
| True | 26 | 49 |

| measure | value |
|---|---|
| recall_turns | 2 |
| recall_containment | 0.500 |
