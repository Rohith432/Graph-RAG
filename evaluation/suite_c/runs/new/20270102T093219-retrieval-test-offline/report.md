# Evaluation: retrieval, suite heldout-c, test split

- Started 2027-01-02T09:32:08+00:00, took 10 s
- Commit `3b0e043335d27226d70b827d4a527d3eb531f7e8`
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "understand": true, "judge": true, "history_turns": 6, "conversation_days": 30, "max_facts": 50, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "892e8bb7bf61daafd7268c4f9753d73ee2d973495b3cba22e9ac3177e3f9b268", "graph_gold_sha256": "7ce9cc3558c51d785180607ac228ba572a649f843b6b57c8f21c78eb0e66cae6", "questions_sha256": {"test": "938591d9ea5ab6d79f04e6cc612300c190f725cbf416320c8628ed8f9785cfa0"}, "lists_sha256": {"test": "57a2990bd0ade5e6183064180f88626f83c77573cadd38f22c57caa2427eb347"}, "intents_sha256": {}, "conversations_sha256": {}}

Indexing the corpus took 7.0 s.

## Retrieval

**recall@5, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 75 | -0.022 | -0.071 | 0.027 | 0.625 | 1.000 |
| multi_hop | 75 | -0.022 | -0.071 | 0.027 | 0.625 | 1.000 |
| auto | 75 | -0.022 | -0.071 | 0.027 | 0.625 | 1.000 |

**ndcg@10, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 75 | -0.007 | -0.029 | 0.014 | 0.513 | 1.000 |
| multi_hop | 75 | -0.007 | -0.029 | 0.014 | 0.513 | 1.000 |
| auto | 75 | -0.007 | -0.029 | 0.014 | 0.513 | 1.000 |

**all_evidence@5, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 75 | -0.027 | -0.080 | 0.027 | 0.625 | 1.000 |
| multi_hop | 75 | -0.027 | -0.080 | 0.027 | 0.625 | 1.000 |
| auto | 75 | -0.027 | -0.080 | 0.027 | 0.625 | 1.000 |

| mode | recall@5 | recall@10 | precision@5 | hit@5 | mrr@10 | ndcg@10 | all_evidence@5 | all_evidence@10 | path_f1 | path_exact | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.860 | 0.900 | 0.205 | 0.867 | 0.765 | 0.786 | 0.853 | 0.893 | 0.000 | 0.000 | 1.673 | 1.913 | 0 |
| vector | 0.851 | 0.947 | 0.192 | 0.893 | 0.762 | 0.794 | 0.813 | 0.933 | 0.000 | 0.000 | 3.406 | 3.974 | 0 |
| hybrid | 0.920 | 0.960 | 0.216 | 0.933 | 0.797 | 0.828 | 0.907 | 0.960 | 0.000 | 0.000 | 1.991 | 2.155 | 0 |
| local | 0.898 | 0.951 | 0.216 | 0.920 | 0.792 | 0.821 | 0.880 | 0.947 | 0.000 | 0.000 | 3.514 | 7.600 | 0 |
| multi_hop | 0.898 | 0.951 | 0.216 | 0.920 | 0.792 | 0.821 | 0.880 | 0.947 | 0.000 | 0.000 | 3.906 | 8.841 | 0 |
| auto | 0.898 | 0.951 | 0.216 | 0.920 | 0.792 | 0.821 | 0.880 | 0.947 | 0.000 | 0.000 | 3.551 | 5.811 | 0 |
| global | 0.844 | 0.933 | 0.203 | 0.880 | 0.780 | 0.804 | 0.813 | 0.933 | 0.000 | 0.000 | 2.911 | 3.234 | 0 |

recall@5 by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | multi_hop | auto | global |
|---|---|---|---|---|---|---|---|---|
| single_fact | 50 | 0.820 | 0.900 | 0.940 | 0.900 | 0.900 | 0.900 | 0.900 |
| two_hop | 7 | 0.929 | 0.500 | 0.857 | 0.857 | 0.857 | 0.857 | 0.786 |
| three_hop | 2 | 1.000 | 0.667 | 1.000 | 0.667 | 0.667 | 0.667 | 0.667 |
| alias | 4 | 1.000 | 0.625 | 0.750 | 1.000 | 1.000 | 1.000 | 0.625 |
| global | 4 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| conflicting | 3 | 1.000 | 0.833 | 1.000 | 1.000 | 1.000 | 1.000 | 0.667 |
| temporal | 5 | 0.800 | 1.000 | 0.800 | 0.800 | 0.800 | 0.800 | 0.600 |
