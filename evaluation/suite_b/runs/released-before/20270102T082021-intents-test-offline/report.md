# Evaluation: intents, suite heldout-b, test split

- Started 2027-01-02T08:20:20+00:00, took 1 s
- Commit `7cd1880534331b7d714ec24505b8df5de8ee4bf9` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "history_turns": 6, "conversation_days": 30, "max_facts": 50, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "b72aa39215f98030894435d6bcc97fb250e2b1ff2f2c6be17a8e06bda7df6f6c", "graph_gold_sha256": "d4df5e88586f0312317b6303fd5cedbcba822cd07f2780936f7123440becfd49", "questions_sha256": {"test": "ac3630de5f1efa36499f6faf011a7bda734f55394e465ecf0ec69e69b75bb877"}, "lists_sha256": {"test": "c4259624019f9b9f7b96f16fd8a073bbfe6f87068b305597a3cba0202ad92b6c"}, "intents_sha256": {"test": "ce6ac2420e80c3c464265dc3ee9d6b5a81528823b3095bbc9833c6801840f386"}, "conversations_sha256": {"test": "ded77fa703094178bc5ebe2e0dc209afc1af9d6656f93ca295e021651606ae20"}}

## Intents

Macro F1 with a 95% bootstrap interval over paraphrase families or conversations

| label | messages | macro_f1 | low | high | macro_f1_accepting_alternatives | accuracy | majority_class | majority_macro_f1 | majority_accuracy |
|---|---|---|---|---|---|---|---|---|---|
| gate | 220 | 0.283 | 0.210 | 0.344 | 0.296 | 0.514 | question | 0.086 | 0.427 |
| route | 94 | 0.549 | 0.422 | 0.649 | 0.710 | 0.606 | lookup | 0.141 | 0.394 |
| needs_history | 94 | 0.903 | 0.807 | 0.978 | 0.903 | 0.947 | False | 0.450 | 0.819 |
| comparison | 94 | 0.891 | 0.733 | 1.000 | 0.891 | 0.968 | False | 0.478 | 0.915 |
| temporal | 94 | 0.911 | 0.812 | 0.981 | 0.931 | 0.957 | False | 0.460 | 0.851 |

Macro F1, difference from the majority class (paired bootstrap)

| label | difference | low | high |
|---|---|---|---|
| gate | 0.198 | 0.125 | 0.258 |
| route | 0.407 | 0.283 | 0.504 |
| needs_history | 0.453 | 0.351 | 0.527 |
| comparison | 0.414 | 0.250 | 0.516 |
| temporal | 0.451 | 0.346 | 0.525 |

### gate

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| remember | 21 | 0 | 0.000 | 0.000 | 0.000 |
| recall | 21 | 6 | 0.833 | 0.238 | 0.370 |
| forget | 21 | 0 | 0.000 | 0.000 | 0.000 |
| feedback | 21 | 2 | 1.000 | 0.095 | 0.174 |
| app_help | 21 | 6 | 0.833 | 0.238 | 0.370 |
| small_talk | 21 | 13 | 0.538 | 0.333 | 0.412 |
| question | 94 | 193 | 0.487 | 1.000 | 0.655 |

Rows: gold. Columns: predicted.

| gold | app_help | feedback | question | recall | small_talk |
|---|---|---|---|---|---|
| remember | 0 | 0 | 21 | 0 | 0 |
| recall | 0 | 0 | 13 | 5 | 3 |
| forget | 0 | 0 | 20 | 1 | 0 |
| feedback | 0 | 2 | 16 | 0 | 3 |
| app_help | 5 | 0 | 16 | 0 | 0 |
| small_talk | 1 | 0 | 13 | 0 | 7 |
| question | 0 | 0 | 94 | 0 | 0 |

### route

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| lookup | 37 | 69 | 0.522 | 0.973 | 0.679 |
| multi_hop | 23 | 6 | 1.000 | 0.261 | 0.414 |
| overview | 15 | 6 | 0.833 | 0.333 | 0.476 |
| list | 19 | 13 | 0.769 | 0.526 | 0.625 |

Rows: gold. Columns: predicted.

| gold | list | lookup | multi_hop | overview |
|---|---|---|---|---|
| lookup | 1 | 36 | 0 | 0 |
| multi_hop | 2 | 15 | 6 | 0 |
| overview | 0 | 10 | 0 | 5 |
| list | 10 | 8 | 0 | 1 |

### needs_history

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| False | 77 | 80 | 0.950 | 0.987 | 0.968 |
| True | 17 | 14 | 0.929 | 0.765 | 0.839 |

Rows: gold. Columns: predicted.

| gold | False | True |
|---|---|---|
| False | 76 | 1 |
| True | 4 | 13 |

### comparison

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| False | 86 | 87 | 0.977 | 0.988 | 0.983 |
| True | 8 | 7 | 0.857 | 0.750 | 0.800 |

Rows: gold. Columns: predicted.

| gold | False | True |
|---|---|---|
| False | 85 | 1 |
| True | 2 | 6 |

### temporal

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| False | 80 | 82 | 0.963 | 0.988 | 0.975 |
| True | 14 | 12 | 0.917 | 0.786 | 0.846 |

Rows: gold. Columns: predicted.

| gold | False | True |
|---|---|---|
| False | 79 | 1 |
| True | 3 | 11 |

### Questions that reach the search

| group | questions | kept_as_question | share |
|---|---|---|---|
| hard negatives | 23 | 23 | 1.000 |
| other questions | 71 | 71 | 1.000 |

| latency and deciding step | p50_ms | p95_ms | model | default | rule |
|---|---|---|---|---|---|
| classifier | 0.137 | 0.217 | 146 | 53 | 21 |
