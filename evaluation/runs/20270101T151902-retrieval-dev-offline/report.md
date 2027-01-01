# Evaluation: retrieval, dev split

- Started 2027-01-01T15:18:52+00:00, took 9 s
- Commit `2bc14b5947428c4a53c938514a4fc61764a7e75e` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 0.05, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}}

Indexing the corpus took 6.7 s.

## Retrieval

**recall@5, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 34 | -0.054 | -0.127 | 0.000 | 0.250 | 0.352 |
| multi_hop | 34 | -0.108 | -0.240 | 0.010 | 0.117 | 0.352 |
| auto | 34 | -0.078 | -0.181 | 0.010 | 0.156 | 0.352 |

**ndcg@10, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 34 | -0.054 | -0.095 | -0.017 | 0.010 | 0.025 |
| multi_hop | 34 | -0.137 | -0.245 | -0.026 | 0.022 | 0.025 |
| auto | 34 | -0.116 | -0.198 | -0.033 | 0.008 | 0.025 |

**all_evidence@5, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 34 | -0.029 | -0.088 | 0.000 | 1.000 | 1.000 |
| multi_hop | 34 | -0.088 | -0.235 | 0.059 | 0.453 | 1.000 |
| auto | 34 | -0.059 | -0.176 | 0.059 | 0.625 | 1.000 |

| mode | recall@5 | recall@10 | precision@5 | hit@5 | mrr@10 | ndcg@10 | all_evidence@5 | all_evidence@10 | path_f1 | path_exact | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.850 | 0.914 | 0.347 | 0.971 | 0.815 | 0.790 | 0.735 | 0.824 | 0.000 | 0.000 | 2.017 | 2.442 | 0 |
| vector | 0.728 | 0.804 | 0.271 | 0.853 | 0.668 | 0.644 | 0.618 | 0.676 | 0.000 | 0.000 | 3.591 | 4.335 | 0 |
| hybrid | 0.811 | 0.892 | 0.306 | 0.971 | 0.786 | 0.754 | 0.676 | 0.794 | 0.000 | 0.000 | 2.205 | 2.607 | 0 |
| local | 0.757 | 0.853 | 0.288 | 0.882 | 0.721 | 0.700 | 0.647 | 0.735 | 0.000 | 0.000 | 4.228 | 12.004 | 0 |
| multi_hop | 0.703 | 0.863 | 0.253 | 0.824 | 0.604 | 0.617 | 0.588 | 0.765 | 0.264 | 0.000 | 7.778 | 13.573 | 0 |
| auto | 0.733 | 0.863 | 0.282 | 0.853 | 0.621 | 0.638 | 0.618 | 0.765 | 0.182 | 0.000 | 4.118 | 9.482 | 0 |
| global | 0.510 | 0.686 | 0.176 | 0.676 | 0.535 | 0.520 | 0.353 | 0.559 | 0.000 | 0.000 | 3.322 | 3.937 | 0 |

recall@5 by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | multi_hop | auto | global |
|---|---|---|---|---|---|---|---|---|
| single_fact | 9 | 1.000 | 0.889 | 1.000 | 1.000 | 0.889 | 1.000 | 0.778 |
| two_hop | 8 | 0.750 | 0.750 | 0.750 | 0.750 | 0.688 | 0.688 | 0.562 |
| three_hop | 4 | 0.354 | 0.312 | 0.396 | 0.312 | 0.479 | 0.479 | 0.375 |
| alias | 4 | 0.875 | 0.875 | 0.875 | 0.875 | 0.625 | 0.625 | 0.125 |
| global | 3 | 1.000 | 0.667 | 0.833 | 0.667 | 1.000 | 0.667 | 0.444 |
| conflicting | 2 | 1.000 | 0.500 | 0.500 | 0.500 | 0.500 | 0.500 | 0.250 |
| temporal | 4 | 1.000 | 0.750 | 1.000 | 0.750 | 0.500 | 0.750 | 0.500 |
