# Evaluation: retrieval, suite heldout-b, test split

- Started 2027-01-02T08:18:37+00:00, took 10 s
- Commit `746ddc1b17effe707279037d359e931d71d1f67a` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "history_turns": 6, "conversation_days": 30, "max_facts": 50, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "b72aa39215f98030894435d6bcc97fb250e2b1ff2f2c6be17a8e06bda7df6f6c", "graph_gold_sha256": "d4df5e88586f0312317b6303fd5cedbcba822cd07f2780936f7123440becfd49", "questions_sha256": {"test": "ac3630de5f1efa36499f6faf011a7bda734f55394e465ecf0ec69e69b75bb877"}, "lists_sha256": {"test": "c4259624019f9b9f7b96f16fd8a073bbfe6f87068b305597a3cba0202ad92b6c"}, "intents_sha256": {"test": "ce6ac2420e80c3c464265dc3ee9d6b5a81528823b3095bbc9833c6801840f386"}, "conversations_sha256": {"test": "ded77fa703094178bc5ebe2e0dc209afc1af9d6656f93ca295e021651606ae20"}}

Indexing the corpus took 7.0 s.

## Retrieval

**recall@5, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 51 | -0.072 | -0.170 | 0.023 | 0.173 | 0.519 |
| multi_hop | 51 | -0.072 | -0.170 | 0.023 | 0.173 | 0.519 |
| auto | 51 | -0.072 | -0.170 | 0.023 | 0.173 | 0.519 |

**ndcg@10, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 51 | -0.023 | -0.060 | 0.008 | 0.192 | 0.577 |
| multi_hop | 51 | -0.023 | -0.060 | 0.008 | 0.192 | 0.577 |
| auto | 51 | -0.023 | -0.060 | 0.008 | 0.192 | 0.577 |

**all_evidence@5, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 51 | -0.078 | -0.196 | 0.039 | 0.344 | 1.000 |
| multi_hop | 51 | -0.078 | -0.196 | 0.039 | 0.344 | 1.000 |
| auto | 51 | -0.078 | -0.196 | 0.039 | 0.344 | 1.000 |

| mode | recall@5 | recall@10 | precision@5 | hit@5 | mrr@10 | ndcg@10 | all_evidence@5 | all_evidence@10 | path_f1 | path_exact | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.804 | 0.869 | 0.224 | 0.902 | 0.713 | 0.722 | 0.686 | 0.824 | 0.000 | 0.000 | 1.750 | 1.966 | 0 |
| vector | 0.745 | 0.879 | 0.208 | 0.863 | 0.521 | 0.590 | 0.647 | 0.843 | 0.000 | 0.000 | 3.253 | 3.754 | 0 |
| hybrid | 0.820 | 0.928 | 0.235 | 0.922 | 0.632 | 0.682 | 0.725 | 0.902 | 0.000 | 0.000 | 2.030 | 2.191 | 0 |
| local | 0.748 | 0.873 | 0.212 | 0.843 | 0.622 | 0.658 | 0.647 | 0.824 | 0.000 | 0.000 | 4.346 | 9.954 | 0 |
| multi_hop | 0.748 | 0.873 | 0.212 | 0.843 | 0.622 | 0.658 | 0.647 | 0.824 | 0.023 | 0.000 | 6.113 | 9.147 | 0 |
| auto | 0.748 | 0.873 | 0.212 | 0.843 | 0.622 | 0.658 | 0.647 | 0.824 | 0.023 | 0.000 | 5.250 | 9.142 | 0 |
| global | 0.752 | 0.879 | 0.216 | 0.804 | 0.612 | 0.653 | 0.706 | 0.824 | 0.000 | 0.000 | 3.031 | 3.495 | 0 |

recall@5 by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | multi_hop | auto | global |
|---|---|---|---|---|---|---|---|---|
| single_fact | 13 | 0.923 | 1.000 | 1.000 | 0.846 | 0.846 | 0.846 | 0.846 |
| two_hop | 12 | 0.750 | 0.667 | 0.750 | 0.708 | 0.708 | 0.708 | 0.750 |
| three_hop | 6 | 0.889 | 0.611 | 0.833 | 0.778 | 0.778 | 0.778 | 0.722 |
| alias | 6 | 0.833 | 0.833 | 0.833 | 0.833 | 0.833 | 0.833 | 0.833 |
| global | 5 | 0.433 | 0.667 | 0.467 | 0.600 | 0.600 | 0.600 | 0.600 |
| conflicting | 3 | 0.833 | 0.667 | 0.833 | 0.667 | 0.667 | 0.667 | 0.667 |
| temporal | 6 | 0.833 | 0.500 | 0.833 | 0.667 | 0.667 | 0.667 | 0.667 |
