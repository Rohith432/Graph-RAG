# Evaluation: retrieval, dev split

- Started 2027-01-01T15:19:38+00:00, took 6 s
- Commit `2bc14b5947428c4a53c938514a4fc61764a7e75e` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 0.05, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}}

Indexing the corpus took 3.7 s.

## Retrieval

**recall@5, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 34 | -0.025 | -0.064 | 0.000 | 0.500 | 0.500 |
| multi_hop | 34 | -0.118 | -0.225 | -0.025 | 0.029 | 0.088 |
| auto | 34 | -0.093 | -0.186 | -0.015 | 0.047 | 0.094 |

**ndcg@10, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 34 | -0.012 | -0.045 | 0.025 | 0.544 | 0.544 |
| multi_hop | 34 | -0.095 | -0.190 | -0.002 | 0.064 | 0.138 |
| auto | 34 | -0.087 | -0.171 | -0.010 | 0.046 | 0.138 |

**all_evidence@5, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 34 | 0.000 | 0.000 | 0.000 | 1.000 | 1.000 |
| multi_hop | 34 | -0.088 | -0.206 | 0.029 | 0.375 | 1.000 |
| auto | 34 | -0.029 | -0.147 | 0.059 | 1.000 | 1.000 |

| mode | recall@5 | recall@10 | precision@5 | hit@5 | mrr@10 | ndcg@10 | all_evidence@5 | all_evidence@10 | path_f1 | path_exact | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.850 | 0.914 | 0.347 | 0.971 | 0.815 | 0.790 | 0.735 | 0.824 | 0.000 | 0.000 | 1.965 | 2.324 | 0 |
| vector | 0.728 | 0.804 | 0.271 | 0.853 | 0.668 | 0.644 | 0.618 | 0.676 | 0.000 | 0.000 | 3.133 | 3.792 | 0 |
| hybrid | 0.811 | 0.892 | 0.306 | 0.971 | 0.786 | 0.754 | 0.676 | 0.794 | 0.000 | 0.000 | 2.221 | 2.492 | 0 |
| local | 0.787 | 0.882 | 0.294 | 0.912 | 0.766 | 0.742 | 0.676 | 0.765 | 0.000 | 0.000 | 5.641 | 18.960 | 0 |
| multi_hop | 0.694 | 0.868 | 0.259 | 0.794 | 0.661 | 0.659 | 0.588 | 0.735 | 0.214 | 0.000 | 8.779 | 22.686 | 0 |
| auto | 0.718 | 0.853 | 0.282 | 0.794 | 0.663 | 0.667 | 0.647 | 0.706 | 0.169 | 0.000 | 4.214 | 10.787 | 0 |
| global | 0.615 | 0.797 | 0.212 | 0.765 | 0.640 | 0.633 | 0.500 | 0.676 | 0.000 | 0.000 | 3.585 | 4.071 | 0 |

recall@5 by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | multi_hop | auto | global |
|---|---|---|---|---|---|---|---|---|
| single_fact | 9 | 1.000 | 0.889 | 1.000 | 1.000 | 0.889 | 1.000 | 0.556 |
| two_hop | 8 | 0.750 | 0.750 | 0.750 | 0.750 | 0.562 | 0.562 | 0.625 |
| three_hop | 4 | 0.354 | 0.312 | 0.396 | 0.312 | 0.479 | 0.479 | 0.229 |
| alias | 4 | 0.875 | 0.875 | 0.875 | 0.875 | 0.500 | 0.500 | 0.625 |
| global | 3 | 1.000 | 0.667 | 0.833 | 0.667 | 0.722 | 0.667 | 0.833 |
| conflicting | 2 | 1.000 | 0.500 | 0.500 | 0.500 | 0.500 | 0.500 | 0.500 |
| temporal | 4 | 1.000 | 0.750 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
