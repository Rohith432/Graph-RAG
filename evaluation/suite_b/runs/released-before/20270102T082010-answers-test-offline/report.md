# Evaluation: answers, suite heldout-b, test split

- Started 2027-01-02T08:19:58+00:00, took 12 s
- Commit `7cd1880534331b7d714ec24505b8df5de8ee4bf9` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "history_turns": 6, "conversation_days": 30, "max_facts": 50, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "b72aa39215f98030894435d6bcc97fb250e2b1ff2f2c6be17a8e06bda7df6f6c", "graph_gold_sha256": "d4df5e88586f0312317b6303fd5cedbcba822cd07f2780936f7123440becfd49", "questions_sha256": {"test": "ac3630de5f1efa36499f6faf011a7bda734f55394e465ecf0ec69e69b75bb877"}, "lists_sha256": {"test": "c4259624019f9b9f7b96f16fd8a073bbfe6f87068b305597a3cba0202ad92b6c"}, "intents_sha256": {"test": "ce6ac2420e80c3c464265dc3ee9d6b5a81528823b3095bbc9833c6801840f386"}, "conversations_sha256": {"test": "ded77fa703094178bc5ebe2e0dc209afc1af9d6656f93ca295e021651606ae20"}}

Indexing the corpus took 7.0 s.

## Answers

`precision`, `recall` and `false_abstain_rate` describe abstention. Answer scores are string matches, a proxy for correctness. `citation_validity` is an integrity check.

**containment, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 51 | 0.007 | -0.078 | 0.085 | 1.000 | 1.000 |
| multi_hop | 51 | 0.007 | -0.078 | 0.085 | 1.000 | 1.000 |
| auto | 51 | 0.007 | -0.078 | 0.085 | 1.000 | 1.000 |

**evidence_coverage, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 51 | 0.010 | -0.069 | 0.088 | 1.000 | 1.000 |
| multi_hop | 51 | 0.010 | -0.069 | 0.088 | 1.000 | 1.000 |
| auto | 51 | 0.010 | -0.069 | 0.088 | 1.000 | 1.000 |

| mode | containment | exact_match | token_f1 | citation_validity | citation_precision | citation_recall | evidence_coverage | answer_words | precision | recall | false_abstain_rate | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.163 | 0.000 | 0.032 | 1.000 | 0.397 | 0.157 | 0.216 | 8.765 | 0.209 | 1.000 | 0.667 | 5.749 | 9.308 | 0 |
| vector | 0.144 | 0.000 | 0.033 | 1.000 | 0.391 | 0.137 | 0.176 | 8.431 | 0.205 | 1.000 | 0.686 | 7.560 | 9.795 | 0 |
| hybrid | 0.163 | 0.000 | 0.032 | 1.000 | 0.397 | 0.157 | 0.196 | 8.824 | 0.209 | 1.000 | 0.667 | 6.019 | 8.942 | 0 |
| local | 0.170 | 0.000 | 0.030 | 1.000 | 0.450 | 0.167 | 0.206 | 9.627 | 0.182 | 0.889 | 0.706 | 10.944 | 19.466 | 0 |
| multi_hop | 0.170 | 0.000 | 0.030 | 1.000 | 0.450 | 0.167 | 0.206 | 9.627 | 0.182 | 0.889 | 0.706 | 11.899 | 20.883 | 0 |
| auto | 0.170 | 0.000 | 0.030 | 1.000 | 0.450 | 0.167 | 0.206 | 9.627 | 0.182 | 0.889 | 0.706 | 11.927 | 21.046 | 0 |
| global | 0.170 | 0.000 | 0.033 | 1.000 | 0.422 | 0.167 | 0.206 | 10.451 | 0.205 | 1.000 | 0.686 | 8.689 | 17.647 | 0 |

containment by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | multi_hop | auto | global |
|---|---|---|---|---|---|---|---|---|
| single_fact | 13 | 0.385 | 0.385 | 0.385 | 0.308 | 0.308 | 0.308 | 0.308 |
| two_hop | 12 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| three_hop | 6 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| alias | 6 | 0.333 | 0.167 | 0.333 | 0.500 | 0.500 | 0.500 | 0.500 |
| global | 5 | 0.267 | 0.267 | 0.267 | 0.333 | 0.333 | 0.333 | 0.333 |
| conflicting | 3 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| temporal | 6 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| unanswerable | 9 | - | - | - | - | - | - | - |
