# Evaluation: intents, suite heldout-b, test split

- Started 2027-01-02T08:19:11+00:00, took 2 s
- Commit `746ddc1b17effe707279037d359e931d71d1f67a` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "history_turns": 6, "conversation_days": 30, "max_facts": 50, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "b72aa39215f98030894435d6bcc97fb250e2b1ff2f2c6be17a8e06bda7df6f6c", "graph_gold_sha256": "d4df5e88586f0312317b6303fd5cedbcba822cd07f2780936f7123440becfd49", "questions_sha256": {"test": "ac3630de5f1efa36499f6faf011a7bda734f55394e465ecf0ec69e69b75bb877"}, "lists_sha256": {"test": "c4259624019f9b9f7b96f16fd8a073bbfe6f87068b305597a3cba0202ad92b6c"}, "intents_sha256": {"test": "ce6ac2420e80c3c464265dc3ee9d6b5a81528823b3095bbc9833c6801840f386"}, "conversations_sha256": {"test": "ded77fa703094178bc5ebe2e0dc209afc1af9d6656f93ca295e021651606ae20"}}

## Intents

Macro F1 with a 95% bootstrap interval over paraphrase families or conversations

| label | messages | macro_f1 | low | high | macro_f1_accepting_alternatives | accuracy | majority_class | majority_macro_f1 | majority_accuracy |
|---|---|---|---|---|---|---|---|---|---|
| gate | 220 | 0.717 | 0.640 | 0.780 | 0.725 | 0.755 | question | 0.086 | 0.427 |
| route | 94 | 0.816 | 0.726 | 0.890 | 0.866 | 0.830 | lookup | 0.141 | 0.394 |
| needs_history | 94 | 0.945 | 0.874 | 1.000 | 0.945 | 0.968 | False | 0.450 | 0.819 |
| comparison | 94 | 0.968 | 0.876 | 1.000 | 0.968 | 0.989 | False | 0.478 | 0.915 |
| temporal | 94 | 0.935 | 0.849 | 1.000 | 0.955 | 0.968 | False | 0.460 | 0.851 |

Macro F1, difference from the majority class (paired bootstrap)

| label | difference | low | high |
|---|---|---|---|
| gate | 0.632 | 0.554 | 0.694 |
| route | 0.675 | 0.582 | 0.754 |
| needs_history | 0.495 | 0.417 | 0.551 |
| comparison | 0.490 | 0.390 | 0.537 |
| temporal | 0.475 | 0.382 | 0.535 |

### gate

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| remember | 21 | 11 | 0.909 | 0.476 | 0.625 |
| recall | 21 | 13 | 0.923 | 0.571 | 0.706 |
| forget | 21 | 11 | 1.000 | 0.524 | 0.688 |
| feedback | 21 | 12 | 1.000 | 0.571 | 0.727 |
| app_help | 21 | 16 | 0.938 | 0.714 | 0.811 |
| small_talk | 21 | 15 | 0.800 | 0.571 | 0.667 |
| question | 94 | 142 | 0.662 | 1.000 | 0.797 |

Rows: gold. Columns: predicted.

| gold | app_help | feedback | forget | question | recall | remember | small_talk |
|---|---|---|---|---|---|---|---|
| remember | 1 | 0 | 0 | 10 | 0 | 10 | 0 |
| recall | 0 | 0 | 0 | 8 | 12 | 0 | 1 |
| forget | 0 | 0 | 11 | 8 | 1 | 1 | 0 |
| feedback | 0 | 12 | 0 | 8 | 0 | 0 | 1 |
| app_help | 15 | 0 | 0 | 5 | 0 | 0 | 1 |
| small_talk | 0 | 0 | 0 | 9 | 0 | 0 | 12 |
| question | 0 | 0 | 0 | 94 | 0 | 0 | 0 |

### route

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| lookup | 37 | 47 | 0.745 | 0.946 | 0.833 |
| multi_hop | 23 | 22 | 0.909 | 0.870 | 0.889 |
| overview | 15 | 10 | 0.900 | 0.600 | 0.720 |
| list | 19 | 15 | 0.933 | 0.737 | 0.824 |

Rows: gold. Columns: predicted.

| gold | list | lookup | multi_hop | overview |
|---|---|---|---|---|
| lookup | 1 | 35 | 1 | 0 |
| multi_hop | 0 | 3 | 20 | 0 |
| overview | 0 | 5 | 1 | 9 |
| list | 14 | 4 | 0 | 1 |

### needs_history

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| False | 77 | 78 | 0.974 | 0.987 | 0.981 |
| True | 17 | 16 | 0.938 | 0.882 | 0.909 |

Rows: gold. Columns: predicted.

| gold | False | True |
|---|---|---|
| False | 76 | 1 |
| True | 2 | 15 |

### comparison

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| False | 86 | 85 | 1.000 | 0.988 | 0.994 |
| True | 8 | 9 | 0.889 | 1.000 | 0.941 |

Rows: gold. Columns: predicted.

| gold | False | True |
|---|---|---|
| False | 85 | 1 |
| True | 0 | 8 |

### temporal

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| False | 80 | 81 | 0.975 | 0.988 | 0.981 |
| True | 14 | 13 | 0.923 | 0.857 | 0.889 |

Rows: gold. Columns: predicted.

| gold | False | True |
|---|---|---|
| False | 79 | 1 |
| True | 2 | 12 |

### Questions that reach the search

| group | questions | kept_as_question | share |
|---|---|---|---|
| hard negatives | 23 | 23 | 1.000 |
| other questions | 71 | 71 | 1.000 |

| latency and deciding step | p50_ms | p95_ms | model | default | rule |
|---|---|---|---|---|---|
| classifier | 1.392 | 1.811 | 165 | 31 | 24 |
