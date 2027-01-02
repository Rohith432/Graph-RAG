# Evaluation: conversations, test split

- Started 2027-01-02T03:38:47+00:00, took 21 s
- Commit `dd2f68beb6c7b0a7fb0870d1d22e17ec35e657dc` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "history_turns": 6, "conversation_days": 30, "max_facts": 50, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}, "intents_sha256": {"dev": "a006bffee46c4f4eb2160ad27099d7520799d8ca7d58b4d07aa08ec680184d85", "test": "86224d9b785ca2f14833d2d7863b76ff499ae1fab480dbf1b603eef31f3c72ef"}, "conversations_sha256": {"dev": "2d31f1caba5cbcf1fed3a9d4a114ab03537b6701b4fb45e8e42d685cf6ee9479", "test": "c630c71c353fae8f83c231cbfb4e76c72a90ad60fbd8c8c2b2dc7bee6fedb12c"}}

Indexing the corpus took 6.2 s.

## Conversations

16 conversations, 100 turns, 88 scored questions. `precision`, `recall` and `false_abstain_rate` describe abstention. Answer scores are string matches, a proxy for correctness. `citation_validity` is an integrity check.

**recall@5, turns that need history, difference from raw** (headline; 95% paired bootstrap interval over conversations, sign-flip p, Holm-adjusted)

| question text | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| history | 63 | 0.086 | -0.012 | 0.193 | 0.148 | 0.148 |
| app | 63 | 0.127 | 0.038 | 0.218 | 0.021 | 0.043 |
| gold | 63 | 0.278 | 0.164 | 0.387 | 0.002 | 0.005 |
| gold, from app | 63 | 0.151 | 0.042 | 0.274 | 0.031 | 0.031 |

**containment, turns that need history, difference from raw** (headline; 95% paired bootstrap interval over conversations, sign-flip p, Holm-adjusted)

| question text | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| history | 63 | -0.190 | -0.302 | -0.081 | 0.009 | 0.023 |
| app | 63 | -0.048 | -0.183 | 0.095 | 0.595 | 0.595 |
| gold | 63 | 0.190 | 0.078 | 0.312 | 0.008 | 0.023 |
| gold, from app | 63 | 0.238 | 0.112 | 0.364 | 0.004 | 0.004 |

**recall@5, all answerable turns, difference from raw** (secondary; 95% paired bootstrap interval over conversations, sign-flip p, Holm-adjusted)

| question text | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| history | 80 | 0.049 | -0.032 | 0.127 | 0.299 | 0.299 |
| app | 80 | 0.100 | 0.030 | 0.173 | 0.021 | 0.043 |
| gold | 80 | 0.225 | 0.137 | 0.304 | 0.001 | 0.004 |
| gold, from app | 80 | 0.125 | 0.038 | 0.217 | 0.031 | 0.031 |

**containment, all answerable turns, difference from raw** (secondary; 95% paired bootstrap interval over conversations, sign-flip p, Holm-adjusted)

| question text | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| history | 80 | -0.175 | -0.265 | -0.084 | 0.004 | 0.013 |
| app | 80 | -0.037 | -0.143 | 0.076 | 0.595 | 0.595 |
| gold | 80 | 0.163 | 0.066 | 0.273 | 0.008 | 0.015 |
| gold, from app | 80 | 0.200 | 0.095 | 0.309 | 0.004 | 0.004 |

| question text | recall@5 | recall@10 | mrr@10 | containment | citation_recall | citation_validity | citation_validity_n | abstained | list_questions | list_precision | list_recall | lists_complete | count_questions | count_accuracy | abstention_precision | abstention_recall | abstention_false_abstain_rate | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| raw | 0.644 | 0.767 | 0.512 | 0.317 | 0.275 | 0.981 | 52 | 0.338 | 10 | 0.429 | 0.097 | 0 | 10 | 0.400 | 0.156 | 0.625 | 0.338 | 10.634 | 16.362 | 0 |
| history | 0.693 | 0.811 | 0.490 | 0.142 | 0.156 | 1.000 | 28 | 0.650 | 10 | 0.500 | 0.032 | 0 | 10 | 0.100 | 0.133 | 1.000 | 0.650 | 27.147 | 153.163 | 0 |
| app | 0.744 | 0.823 | 0.539 | 0.279 | 0.281 | 0.974 | 39 | 0.512 | 10 | 0.400 | 0.065 | 0 | 10 | 0.300 | 0.146 | 0.875 | 0.512 | 18.494 | 35.841 | 0 |
| gold | 0.869 | 0.954 | 0.671 | 0.479 | 0.481 | 1.000 | 54 | 0.325 | 10 | 0.800 | 0.129 | 1 | 10 | 0.400 | 0.235 | 1.000 | 0.325 | 14.565 | 23.693 | 0 |

recall@5 by reference (small groups: descriptive only)

| reference | turns | raw | history | app | gold |
|---|---|---|---|---|---|
| first | 12 | 0.750 | 0.750 | 0.750 | 0.750 |
| pronoun | 27 | 0.520 | 0.700 | 0.660 | 0.900 |
| noun_phrase | 19 | 0.750 | 0.688 | 0.750 | 0.875 |
| return | 2 | 0.500 | 0.750 | 0.500 | 1.000 |
| ellipsis | 13 | 0.636 | 0.764 | 0.773 | 0.727 |
| user_fact | 4 | 0.500 | 0.750 | 1.000 | 1.000 |
| clarification | 5 | 0.600 | 0.400 | 0.800 | 1.000 |
| standalone | 3 | 0.833 | 1.000 | 0.833 | 1.000 |
| switch | 3 | 1.000 | 0.000 | 1.000 | 1.000 |

containment by reference (small groups: descriptive only)

| reference | turns | raw | history | app | gold |
|---|---|---|---|---|---|
| first | 12 | 0.444 | 0.444 | 0.444 | 0.444 |
| pronoun | 27 | 0.360 | 0.120 | 0.200 | 0.560 |
| noun_phrase | 19 | 0.312 | 0.062 | 0.250 | 0.312 |
| return | 2 | 0.000 | 0.000 | 0.500 | 0.500 |
| ellipsis | 13 | 0.273 | 0.091 | 0.182 | 0.364 |
| user_fact | 4 | 0.250 | 0.250 | 0.750 | 0.750 |
| clarification | 5 | 0.000 | 0.000 | 0.000 | 0.600 |
| standalone | 3 | 0.333 | 0.000 | 0.333 | 0.333 |
| switch | 3 | 0.500 | 0.000 | 0.500 | 1.000 |

recall@5 by form (small groups: descriptive only)

| form | turns | raw | history | app | gold |
|---|---|---|---|---|---|
| fact | 57 | 0.632 | 0.614 | 0.728 | 0.868 |
| list | 10 | 0.700 | 0.800 | 0.750 | 0.900 |
| unanswerable | 8 | - | - | - | - |
| count | 10 | 0.650 | 0.940 | 0.750 | 0.800 |
| comparison | 3 | 0.667 | 1.000 | 1.000 | 1.000 |

containment by form (small groups: descriptive only)

| form | turns | raw | history | app | gold |
|---|---|---|---|---|---|
| fact | 57 | 0.351 | 0.175 | 0.325 | 0.570 |
| list | 10 | 0.133 | 0.033 | 0.083 | 0.183 |
| unanswerable | 8 | - | - | - | - |
| count | 10 | 0.400 | 0.100 | 0.300 | 0.400 |
| comparison | 3 | 0.000 | 0.000 | 0.000 | 0.000 |

### Rewriting

| carried entities | turns | added | added_right | wanted | wanted_found | to_avoid_added | precision | recall |
|---|---|---|---|---|---|---|---|---|
| all turns | 88 | 37 | 30 | 70 | 29 | 2 | 0.811 | 0.414 |
| first | 12 | 0 | 0 | 0 | 0 | 0 | - | - |
| pronoun | 27 | 20 | 15 | 30 | 15 | 1 | 0.750 | 0.500 |
| noun_phrase | 19 | 5 | 5 | 19 | 5 | 0 | 1.000 | 0.263 |
| return | 2 | 1 | 1 | 2 | 1 | 0 | 1.000 | 0.500 |
| ellipsis | 13 | 7 | 5 | 12 | 4 | 1 | 0.714 | 0.333 |
| user_fact | 4 | 4 | 4 | 4 | 4 | 0 | 1.000 | 1.000 |
| clarification | 5 | 0 | 0 | 3 | 0 | 0 | - | 0.000 |
| standalone | 3 | 0 | 0 | 0 | 0 | 0 | - | - |
| switch | 3 | 0 | 0 | 0 | 0 | 0 | - | - |

| measure | value |
|---|---|
| changed_when_history_is_needed | 0.643 |
| changed_when_it_is_not | 0.000 |
| word_f1_with_gold_rewrite | 0.738 |

### Clarifying questions

| system | asked | should_have_asked | right | precision | recall | f1 |
|---|---|---|---|---|---|---|
| application | 5 | 5 | 3 | 0.600 | 0.600 | 0.600 |

### Isolation (every row except the first and the refusals should be 0)

| check | value |
|---|---|
| follow_ups_by_a_stranger | 75 |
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
| gate | 100 | 0.776 | 0.663 | 1.000 | 0.776 | 0.980 | question | 0.161 | 0.930 |
| route | 88 | 0.630 | 0.434 | 0.852 | 0.855 | 0.830 | lookup | 0.298 | 0.807 |
| needs_history | 88 | 0.626 | 0.522 | 0.701 | 0.626 | 0.648 | True | 0.443 | 0.795 |

Macro F1, difference from the majority class (paired bootstrap)

| label | difference | low | high |
|---|---|---|---|
| gate | 0.615 | 0.000 | 0.706 |
| route | 0.332 | 0.124 | 0.548 |
| needs_history | 0.183 | 0.068 | 0.268 |

### gate

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| question | 93 | 95 | 0.979 | 1.000 | 0.989 |
| remember | 2 | 2 | 1.000 | 1.000 | 1.000 |
| recall | 2 | 1 | 1.000 | 0.500 | 0.667 |
| small_talk | 1 | 1 | 1.000 | 1.000 | 1.000 |
| feedback | 1 | 0 | 0.000 | 0.000 | 0.000 |
| forget | 1 | 1 | 1.000 | 1.000 | 1.000 |

Rows: gold. Columns: predicted.

| gold | forget | question | recall | remember | small_talk |
|---|---|---|---|---|---|
| question | 0 | 93 | 0 | 0 | 0 |
| remember | 0 | 0 | 0 | 2 | 0 |
| recall | 0 | 1 | 1 | 0 | 0 |
| small_talk | 0 | 0 | 0 | 0 | 1 |
| feedback | 0 | 1 | 0 | 0 | 0 |
| forget | 1 | 0 | 0 | 0 | 0 |

### route

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| lookup | 71 | 66 | 0.924 | 0.859 | 0.891 |
| multi_hop | 4 | 2 | 0.500 | 0.250 | 0.333 |
| list | 13 | 20 | 0.550 | 0.846 | 0.667 |

Rows: gold. Columns: predicted.

| gold | list | lookup | multi_hop |
|---|---|---|---|
| lookup | 9 | 61 | 1 |
| multi_hop | 0 | 3 | 1 |
| list | 11 | 2 | 0 |

### needs_history

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| False | 18 | 49 | 0.367 | 1.000 | 0.537 |
| True | 70 | 39 | 1.000 | 0.557 | 0.716 |

Rows: gold. Columns: predicted.

| gold | False | True |
|---|---|---|
| False | 18 | 0 |
| True | 31 | 39 |

| measure | value |
|---|---|
| recall_turns | 2 |
| recall_containment | 0.500 |
