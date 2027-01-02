# Evaluation: answers, suite heldout-b, test split

- Started 2027-01-02T08:18:47+00:00, took 14 s
- Commit `746ddc1b17effe707279037d359e931d71d1f67a` with uncommitted changes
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
| local | 51 | 0.007 | -0.052 | 0.065 | 1.000 | 1.000 |
| multi_hop | 51 | 0.007 | -0.052 | 0.065 | 1.000 | 1.000 |
| auto | 51 | -0.013 | -0.078 | 0.052 | 1.000 | 1.000 |

**evidence_coverage, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 51 | 0.010 | -0.049 | 0.069 | 1.000 | 1.000 |
| multi_hop | 51 | 0.010 | -0.049 | 0.069 | 1.000 | 1.000 |
| auto | 51 | -0.010 | -0.078 | 0.059 | 1.000 | 1.000 |

| mode | containment | exact_match | token_f1 | citation_validity | citation_precision | citation_recall | evidence_coverage | answer_words | precision | recall | false_abstain_rate | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.183 | 0.000 | 0.048 | 1.000 | 0.456 | 0.176 | 0.216 | 8.667 | 0.190 | 0.889 | 0.667 | 8.486 | 13.034 | 0 |
| vector | 0.163 | 0.000 | 0.049 | 1.000 | 0.426 | 0.157 | 0.196 | 8.451 | 0.209 | 1.000 | 0.667 | 9.820 | 14.247 | 0 |
| hybrid | 0.183 | 0.000 | 0.048 | 1.000 | 0.431 | 0.176 | 0.216 | 8.843 | 0.195 | 0.889 | 0.647 | 8.201 | 12.849 | 0 |
| local | 0.190 | 0.000 | 0.045 | 1.000 | 0.550 | 0.186 | 0.225 | 9.078 | 0.163 | 0.778 | 0.706 | 14.629 | 23.694 | 0 |
| multi_hop | 0.190 | 0.000 | 0.045 | 1.000 | 0.550 | 0.186 | 0.225 | 9.078 | 0.163 | 0.778 | 0.706 | 15.937 | 24.766 | 0 |
| auto | 0.170 | 0.000 | 0.043 | 1.000 | 0.533 | 0.167 | 0.206 | 8.529 | 0.163 | 0.778 | 0.706 | 22.110 | 34.731 | 0 |
| global | 0.190 | 0.000 | 0.045 | 1.000 | 0.550 | 0.186 | 0.206 | 8.882 | 0.200 | 1.000 | 0.706 | 11.879 | 20.386 | 0 |

containment by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | multi_hop | auto | global |
|---|---|---|---|---|---|---|---|---|
| single_fact | 13 | 0.385 | 0.385 | 0.385 | 0.385 | 0.385 | 0.385 | 0.385 |
| two_hop | 12 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| three_hop | 6 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| alias | 6 | 0.500 | 0.333 | 0.500 | 0.500 | 0.500 | 0.500 | 0.500 |
| global | 5 | 0.267 | 0.267 | 0.267 | 0.333 | 0.333 | 0.133 | 0.333 |
| conflicting | 3 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| temporal | 6 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| unanswerable | 9 | - | - | - | - | - | - | - |
