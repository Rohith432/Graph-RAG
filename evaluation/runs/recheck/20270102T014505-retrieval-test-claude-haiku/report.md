# Evaluation: retrieval, test split

- Started 2027-01-02T01:44:57+00:00, took 7 s
- Commit `5ca1ef39de02642a0b1a3e372778a3bfb8c504f7` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}}

Indexing the corpus took 4.1 s.

## Retrieval

**recall@5, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 51 | 0.060 | -0.010 | 0.144 | 0.148 | 0.445 |
| multi_hop | 51 | 0.051 | -0.025 | 0.137 | 0.246 | 0.492 |
| auto | 51 | 0.051 | -0.025 | 0.137 | 0.246 | 0.492 |

**ndcg@10, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 51 | 0.014 | -0.010 | 0.038 | 0.279 | 0.838 |
| multi_hop | 51 | 0.013 | -0.011 | 0.037 | 0.309 | 0.838 |
| auto | 51 | 0.013 | -0.011 | 0.037 | 0.309 | 0.838 |

**all_evidence@5, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 51 | 0.059 | -0.059 | 0.176 | 0.508 | 1.000 |
| multi_hop | 51 | 0.039 | -0.078 | 0.157 | 0.754 | 1.000 |
| auto | 51 | 0.039 | -0.078 | 0.157 | 0.754 | 1.000 |

| mode | recall@5 | recall@10 | precision@5 | hit@5 | mrr@10 | ndcg@10 | all_evidence@5 | all_evidence@10 | path_f1 | path_exact | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.866 | 0.926 | 0.365 | 0.941 | 0.795 | 0.769 | 0.784 | 0.902 | 0.000 | 0.000 | 1.991 | 2.286 | 0 |
| vector | 0.779 | 0.894 | 0.290 | 0.882 | 0.605 | 0.635 | 0.686 | 0.824 | 0.000 | 0.000 | 3.069 | 3.373 | 0 |
| hybrid | 0.835 | 0.954 | 0.333 | 0.902 | 0.705 | 0.709 | 0.765 | 0.922 | 0.000 | 0.000 | 2.205 | 2.467 | 0 |
| local | 0.895 | 0.954 | 0.357 | 0.961 | 0.715 | 0.723 | 0.824 | 0.922 | 0.000 | 0.000 | 4.949 | 12.997 | 0 |
| multi_hop | 0.886 | 0.954 | 0.353 | 0.961 | 0.715 | 0.722 | 0.804 | 0.922 | 0.264 | 0.091 | 8.544 | 11.774 | 0 |
| auto | 0.886 | 0.954 | 0.353 | 0.961 | 0.715 | 0.722 | 0.804 | 0.922 | 0.214 | 0.091 | 4.713 | 10.129 | 0 |
| global | 0.796 | 0.861 | 0.290 | 0.902 | 0.700 | 0.674 | 0.667 | 0.784 | 0.000 | 0.000 | 3.325 | 3.888 | 0 |

recall@5 by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | multi_hop | auto | global |
|---|---|---|---|---|---|---|---|---|
| single_fact | 13 | 0.923 | 0.846 | 0.923 | 0.923 | 0.923 | 0.923 | 0.846 |
| two_hop | 12 | 0.875 | 0.750 | 0.833 | 0.875 | 0.833 | 0.833 | 0.667 |
| three_hop | 6 | 0.694 | 0.708 | 0.764 | 0.778 | 0.778 | 0.778 | 0.681 |
| alias | 6 | 1.000 | 0.833 | 0.833 | 1.000 | 1.000 | 1.000 | 1.000 |
| global | 5 | 0.700 | 0.300 | 0.600 | 0.900 | 0.900 | 0.900 | 0.700 |
| conflicting | 3 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| temporal | 6 | 0.833 | 1.000 | 0.833 | 0.833 | 0.833 | 0.833 | 0.833 |
