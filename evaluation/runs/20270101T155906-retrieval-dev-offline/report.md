# Evaluation: retrieval, dev split

- Started 2027-01-01T15:58:56+00:00, took 10 s
- Commit `65b643cbfc11f6c1923caeabe858eb1ff9ab61ca` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}}

Indexing the corpus took 7.1 s.

## Retrieval

**recall@5, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 34 | 0.054 | -0.005 | 0.118 | 0.219 | 0.656 |
| multi_hop | 34 | 0.054 | -0.005 | 0.118 | 0.219 | 0.656 |
| auto | 34 | 0.054 | -0.005 | 0.118 | 0.219 | 0.656 |

**ndcg@10, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 34 | 0.007 | -0.020 | 0.033 | 0.641 | 1.000 |
| multi_hop | 34 | 0.007 | -0.020 | 0.033 | 0.641 | 1.000 |
| auto | 34 | 0.007 | -0.020 | 0.033 | 0.641 | 1.000 |

**all_evidence@5, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 34 | 0.059 | -0.059 | 0.176 | 0.625 | 1.000 |
| multi_hop | 34 | 0.059 | -0.059 | 0.176 | 0.625 | 1.000 |
| auto | 34 | 0.059 | -0.059 | 0.176 | 0.625 | 1.000 |

| mode | recall@5 | recall@10 | precision@5 | hit@5 | mrr@10 | ndcg@10 | all_evidence@5 | all_evidence@10 | path_f1 | path_exact | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.836 | 0.900 | 0.335 | 0.971 | 0.800 | 0.772 | 0.706 | 0.794 | 0.000 | 0.000 | 2.058 | 2.424 | 0 |
| vector | 0.713 | 0.819 | 0.265 | 0.853 | 0.623 | 0.613 | 0.588 | 0.676 | 0.000 | 0.000 | 3.314 | 4.096 | 0 |
| hybrid | 0.797 | 0.892 | 0.300 | 0.941 | 0.793 | 0.759 | 0.676 | 0.794 | 0.000 | 0.000 | 2.328 | 2.918 | 0 |
| local | 0.850 | 0.880 | 0.329 | 0.971 | 0.797 | 0.766 | 0.735 | 0.765 | 0.000 | 0.000 | 4.816 | 14.638 | 0 |
| multi_hop | 0.850 | 0.880 | 0.329 | 0.971 | 0.797 | 0.766 | 0.735 | 0.765 | 0.264 | 0.000 | 8.329 | 12.923 | 0 |
| auto | 0.850 | 0.880 | 0.329 | 0.971 | 0.797 | 0.766 | 0.735 | 0.765 | 0.182 | 0.000 | 4.591 | 9.879 | 0 |
| global | 0.765 | 0.897 | 0.276 | 0.912 | 0.790 | 0.757 | 0.618 | 0.794 | 0.000 | 0.000 | 3.386 | 3.816 | 0 |

recall@5 by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | multi_hop | auto | global |
|---|---|---|---|---|---|---|---|---|
| single_fact | 9 | 1.000 | 0.889 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| two_hop | 8 | 0.750 | 0.688 | 0.750 | 0.812 | 0.812 | 0.812 | 0.688 |
| three_hop | 4 | 0.354 | 0.312 | 0.396 | 0.604 | 0.604 | 0.604 | 0.375 |
| alias | 4 | 0.875 | 0.875 | 0.875 | 0.875 | 0.875 | 0.875 | 0.875 |
| global | 3 | 0.833 | 0.667 | 0.667 | 0.833 | 0.833 | 0.833 | 0.667 |
| conflicting | 2 | 1.000 | 0.500 | 0.500 | 0.500 | 0.500 | 0.500 | 0.250 |
| temporal | 4 | 1.000 | 0.750 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
