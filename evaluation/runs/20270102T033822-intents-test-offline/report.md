# Evaluation: intents, test split

- Started 2027-01-02T03:38:20+00:00, took 1 s
- Commit `dd2f68beb6c7b0a7fb0870d1d22e17ec35e657dc`
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "history_turns": 6, "conversation_days": 30, "max_facts": 50, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}, "intents_sha256": {"dev": "a006bffee46c4f4eb2160ad27099d7520799d8ca7d58b4d07aa08ec680184d85", "test": "86224d9b785ca2f14833d2d7863b76ff499ae1fab480dbf1b603eef31f3c72ef"}, "conversations_sha256": {"dev": "2d31f1caba5cbcf1fed3a9d4a114ab03537b6701b4fb45e8e42d685cf6ee9479", "test": "c630c71c353fae8f83c231cbfb4e76c72a90ad60fbd8c8c2b2dc7bee6fedb12c"}}

## Intents

Macro F1 with a 95% bootstrap interval over paraphrase families or conversations

| label | messages | macro_f1 | low | high | macro_f1_accepting_alternatives | accuracy | majority_class | majority_macro_f1 | majority_accuracy |
|---|---|---|---|---|---|---|---|---|---|
| gate | 200 | 0.663 | 0.543 | 0.748 | 0.663 | 0.810 | question | 0.110 | 0.630 |
| route | 126 | 0.650 | 0.554 | 0.734 | 0.755 | 0.675 | lookup | 0.127 | 0.341 |
| needs_history | 126 | 0.921 | 0.839 | 0.982 | 0.921 | 0.960 | False | 0.462 | 0.857 |
| comparison | 126 | 0.894 | 0.738 | 1.000 | 0.894 | 0.976 | False | 0.481 | 0.929 |
| temporal | 126 | 0.839 | 0.714 | 0.933 | 0.871 | 0.937 | False | 0.466 | 0.873 |

Macro F1, difference from the majority class (paired bootstrap)

| label | difference | low | high |
|---|---|---|---|
| gate | 0.552 | 0.432 | 0.636 |
| route | 0.523 | 0.429 | 0.606 |
| needs_history | 0.459 | 0.369 | 0.521 |
| comparison | 0.412 | 0.254 | 0.512 |
| temporal | 0.373 | 0.241 | 0.467 |

### gate

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| small_talk | 12 | 9 | 1.000 | 0.750 | 0.857 |
| app_help | 16 | 8 | 1.000 | 0.500 | 0.667 |
| remember | 12 | 5 | 1.000 | 0.417 | 0.588 |
| recall | 12 | 8 | 1.000 | 0.667 | 0.800 |
| forget | 11 | 3 | 1.000 | 0.273 | 0.429 |
| feedback | 11 | 3 | 1.000 | 0.273 | 0.429 |
| question | 126 | 164 | 0.768 | 1.000 | 0.869 |

Rows: gold. Columns: predicted.

| gold | app_help | feedback | forget | question | recall | remember | small_talk |
|---|---|---|---|---|---|---|---|
| small_talk | 0 | 0 | 0 | 3 | 0 | 0 | 9 |
| app_help | 8 | 0 | 0 | 8 | 0 | 0 | 0 |
| remember | 0 | 0 | 0 | 7 | 0 | 5 | 0 |
| recall | 0 | 0 | 0 | 4 | 8 | 0 | 0 |
| forget | 0 | 0 | 3 | 8 | 0 | 0 | 0 |
| feedback | 0 | 3 | 0 | 8 | 0 | 0 | 0 |
| question | 0 | 0 | 0 | 126 | 0 | 0 | 0 |

### route

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| lookup | 43 | 72 | 0.556 | 0.930 | 0.696 |
| multi_hop | 26 | 12 | 0.833 | 0.385 | 0.526 |
| overview | 24 | 11 | 1.000 | 0.458 | 0.629 |
| list | 33 | 31 | 0.774 | 0.727 | 0.750 |

Rows: gold. Columns: predicted.

| gold | list | lookup | multi_hop | overview |
|---|---|---|---|---|
| lookup | 2 | 40 | 1 | 0 |
| multi_hop | 3 | 13 | 10 | 0 |
| overview | 2 | 11 | 0 | 11 |
| list | 24 | 8 | 1 | 0 |

### needs_history

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| False | 108 | 107 | 0.981 | 0.972 | 0.977 |
| True | 18 | 19 | 0.842 | 0.889 | 0.865 |

Rows: gold. Columns: predicted.

| gold | False | True |
|---|---|---|
| False | 105 | 3 |
| True | 2 | 16 |

### comparison

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| False | 117 | 120 | 0.975 | 1.000 | 0.987 |
| True | 9 | 6 | 1.000 | 0.667 | 0.800 |

Rows: gold. Columns: predicted.

| gold | False | True |
|---|---|---|
| False | 117 | 0 |
| True | 3 | 6 |

### temporal

| class | gold | predicted | precision | recall | f1 |
|---|---|---|---|---|---|
| False | 110 | 114 | 0.947 | 0.982 | 0.964 |
| True | 16 | 12 | 0.833 | 0.625 | 0.714 |

Rows: gold. Columns: predicted.

| gold | False | True |
|---|---|---|
| False | 108 | 2 |
| True | 6 | 10 |

### Questions that reach the search

| group | questions | kept_as_question | share |
|---|---|---|---|
| hard negatives | 23 | 23 | 1.000 |
| other questions | 103 | 103 | 1.000 |

| latency and deciding step | p50_ms | p95_ms | rule | model | default |
|---|---|---|---|---|---|
| classifier | 0.136 | 0.209 | 58 | 121 | 21 |
