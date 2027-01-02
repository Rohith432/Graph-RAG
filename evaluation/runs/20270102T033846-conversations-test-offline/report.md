# Evaluation: conversations, test split

- Started 2027-01-02T03:38:22+00:00, took 24 s
- Commit `dd2f68beb6c7b0a7fb0870d1d22e17ec35e657dc` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "history_turns": 6, "conversation_days": 30, "max_facts": 50, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}, "intents_sha256": {"dev": "a006bffee46c4f4eb2160ad27099d7520799d8ca7d58b4d07aa08ec680184d85", "test": "86224d9b785ca2f14833d2d7863b76ff499ae1fab480dbf1b603eef31f3c72ef"}, "conversations_sha256": {"dev": "2d31f1caba5cbcf1fed3a9d4a114ab03537b6701b4fb45e8e42d685cf6ee9479", "test": "c630c71c353fae8f83c231cbfb4e76c72a90ad60fbd8c8c2b2dc7bee6fedb12c"}}

Indexing the corpus took 9.2 s.

## Conversations

16 conversations, 100 turns, 88 scored questions. `precision`, `recall` and `false_abstain_rate` describe abstention. Answer scores are string matches, a proxy for correctness. `citation_validity` is an integrity check.

**recall@5, turns that need history, difference from raw** (headline; 95% paired bootstrap interval over conversations, sign-flip p, Holm-adjusted)

| question text | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| history | 63 | 0.135 | 0.029 | 0.242 | 0.047 | 0.094 |
| app | 63 | 0.087 | -0.016 | 0.197 | 0.183 | 0.183 |
| gold | 63 | 0.270 | 0.125 | 0.397 | 0.006 | 0.017 |
| gold, from app | 63 | 0.183 | 0.062 | 0.321 | 0.018 | 0.018 |

**containment, turns that need history, difference from raw** (headline; 95% paired bootstrap interval over conversations, sign-flip p, Holm-adjusted)

| question text | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| history | 63 | -0.206 | -0.333 | -0.079 | 0.009 | 0.026 |
| app | 63 | -0.079 | -0.188 | 0.035 | 0.250 | 0.250 |
| gold | 63 | 0.151 | 0.015 | 0.287 | 0.067 | 0.135 |
| gold, from app | 63 | 0.230 | 0.110 | 0.356 | 0.004 | 0.004 |

**recall@5, all answerable turns, difference from raw** (secondary; 95% paired bootstrap interval over conversations, sign-flip p, Holm-adjusted)

| question text | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| history | 80 | 0.094 | 0.000 | 0.194 | 0.117 | 0.234 |
| app | 80 | 0.069 | -0.013 | 0.157 | 0.183 | 0.234 |
| gold | 80 | 0.219 | 0.105 | 0.312 | 0.005 | 0.015 |
| gold, from app | 80 | 0.150 | 0.055 | 0.256 | 0.016 | 0.016 |

**containment, all answerable turns, difference from raw** (secondary; 95% paired bootstrap interval over conversations, sign-flip p, Holm-adjusted)

| question text | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| history | 80 | -0.200 | -0.302 | -0.094 | 0.003 | 0.008 |
| app | 80 | -0.062 | -0.146 | 0.028 | 0.250 | 0.250 |
| gold | 80 | 0.119 | 0.012 | 0.231 | 0.067 | 0.135 |
| gold, from app | 80 | 0.181 | 0.087 | 0.284 | 0.004 | 0.004 |

| question text | recall@5 | recall@10 | mrr@10 | containment | citation_recall | abstained | citation_validity | citation_validity_n | list_questions | list_precision | list_recall | lists_complete | count_questions | count_accuracy | abstention_precision | abstention_recall | abstention_false_abstain_rate | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| raw | 0.637 | 0.750 | 0.507 | 0.327 | 0.263 | 0.338 | 0.981 | 52 | 10 | 0.429 | 0.097 | 0 | 10 | 0.400 | 0.156 | 0.625 | 0.338 | 10.539 | 16.307 | 0 |
| history | 0.731 | 0.831 | 0.487 | 0.127 | 0.113 | 0.625 | 1.000 | 30 | 10 | 0.286 | 0.065 | 0 | 10 | 0.100 | 0.138 | 1.000 | 0.625 | 27.506 | 123.658 | 0 |
| app | 0.706 | 0.787 | 0.532 | 0.265 | 0.225 | 0.550 | 0.972 | 36 | 10 | 0.500 | 0.097 | 0 | 10 | 0.300 | 0.154 | 1.000 | 0.550 | 18.213 | 37.606 | 0 |
| gold | 0.856 | 0.906 | 0.663 | 0.446 | 0.431 | 0.325 | 1.000 | 54 | 10 | 0.800 | 0.129 | 1 | 10 | 0.400 | 0.212 | 0.875 | 0.325 | 14.370 | 22.482 | 0 |

recall@5 by reference (small groups: descriptive only)

| reference | turns | raw | history | app | gold |
|---|---|---|---|---|---|
| first | 12 | 0.750 | 0.750 | 0.750 | 0.750 |
| pronoun | 27 | 0.520 | 0.780 | 0.660 | 0.880 |
| noun_phrase | 19 | 0.750 | 0.625 | 0.688 | 0.875 |
| return | 2 | 0.500 | 0.500 | 0.500 | 1.000 |
| ellipsis | 13 | 0.636 | 0.909 | 0.636 | 0.727 |
| user_fact | 4 | 0.500 | 0.750 | 1.000 | 1.000 |
| clarification | 5 | 0.600 | 0.600 | 0.800 | 1.000 |
| standalone | 3 | 0.667 | 1.000 | 0.667 | 0.833 |
| switch | 3 | 1.000 | 0.000 | 1.000 | 1.000 |

containment by reference (small groups: descriptive only)

| reference | turns | raw | history | app | gold |
|---|---|---|---|---|---|
| first | 12 | 0.472 | 0.472 | 0.472 | 0.472 |
| pronoun | 27 | 0.340 | 0.060 | 0.100 | 0.440 |
| noun_phrase | 19 | 0.312 | 0.062 | 0.312 | 0.312 |
| return | 2 | 0.000 | 0.000 | 0.000 | 0.500 |
| ellipsis | 13 | 0.273 | 0.091 | 0.182 | 0.364 |
| user_fact | 4 | 0.250 | 0.250 | 0.750 | 0.750 |
| clarification | 5 | 0.000 | 0.000 | 0.000 | 0.600 |
| standalone | 3 | 0.333 | 0.000 | 0.333 | 0.333 |
| switch | 3 | 1.000 | 0.000 | 1.000 | 1.000 |

recall@5 by form (small groups: descriptive only)

| form | turns | raw | history | app | gold |
|---|---|---|---|---|---|
| fact | 57 | 0.614 | 0.640 | 0.693 | 0.860 |
| list | 10 | 0.700 | 0.900 | 0.700 | 0.900 |
| unanswerable | 8 | - | - | - | - |
| count | 10 | 0.700 | 1.000 | 0.700 | 0.750 |
| comparison | 3 | 0.667 | 1.000 | 1.000 | 1.000 |

containment by form (small groups: descriptive only)

| form | turns | raw | history | app | gold |
|---|---|---|---|---|---|
| fact | 57 | 0.368 | 0.140 | 0.289 | 0.518 |
| list | 10 | 0.117 | 0.067 | 0.117 | 0.167 |
| unanswerable | 8 | - | - | - | - |
| count | 10 | 0.400 | 0.100 | 0.300 | 0.400 |
| comparison | 3 | 0.000 | 0.167 | 0.167 | 0.167 |

### Rewriting

| carried entities | turns | added | added_right | wanted | wanted_found | to_avoid_added | precision | recall |
|---|---|---|---|---|---|---|---|---|
| all turns | 88 | 29 | 22 | 70 | 21 | 2 | 0.759 | 0.300 |
| first | 12 | 0 | 0 | 0 | 0 | 0 | - | - |
| pronoun | 27 | 14 | 9 | 30 | 9 | 1 | 0.643 | 0.300 |
| noun_phrase | 19 | 4 | 4 | 19 | 4 | 0 | 1.000 | 0.211 |
| return | 2 | 0 | 0 | 2 | 0 | 0 | - | 0.000 |
| ellipsis | 13 | 7 | 5 | 12 | 4 | 1 | 0.714 | 0.333 |
| user_fact | 4 | 4 | 4 | 4 | 4 | 0 | 1.000 | 1.000 |
| clarification | 5 | 0 | 0 | 3 | 0 | 0 | - | 0.000 |
| standalone | 3 | 0 | 0 | 0 | 0 | 0 | - | - |
| switch | 3 | 0 | 0 | 0 | 0 | 0 | - | - |

| measure | value |
|---|---|
| changed_when_history_is_needed | 0.614 |
| changed_when_it_is_not | 0.000 |
| word_f1_with_gold_rewrite | 0.726 |

### Clarifying questions

| system | asked | should_have_asked | right | precision | recall | f1 |
|---|---|---|---|---|---|---|
| application | 6 | 5 | 3 | 0.500 | 0.600 | 0.545 |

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
| route | 88 | 0.712 | 0.485 | 0.881 | 0.855 | 0.841 | lookup | 0.298 | 0.807 |
| needs_history | 88 | 0.626 | 0.522 | 0.701 | 0.626 | 0.648 | True | 0.443 | 0.795 |

Macro F1, difference from the majority class (paired bootstrap)

| label | difference | low | high |
|---|---|---|---|
| gate | 0.615 | 0.000 | 0.706 |
| route | 0.414 | 0.179 | 0.586 |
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
| lookup | 71 | 65 | 0.938 | 0.859 | 0.897 |
| multi_hop | 4 | 3 | 0.667 | 0.500 | 0.571 |
| list | 13 | 20 | 0.550 | 0.846 | 0.667 |

Rows: gold. Columns: predicted.

| gold | list | lookup | multi_hop |
|---|---|---|---|
| lookup | 9 | 61 | 1 |
| multi_hop | 0 | 2 | 2 |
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
