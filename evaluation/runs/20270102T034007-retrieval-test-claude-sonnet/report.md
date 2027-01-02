# Evaluation: retrieval, test split

- Started 2027-01-02T03:39:57+00:00, took 10 s
- Commit `dd2f68beb6c7b0a7fb0870d1d22e17ec35e657dc` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "history_turns": 6, "conversation_days": 30, "max_facts": 50, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}, "intents_sha256": {"dev": "a006bffee46c4f4eb2160ad27099d7520799d8ca7d58b4d07aa08ec680184d85", "test": "86224d9b785ca2f14833d2d7863b76ff499ae1fab480dbf1b603eef31f3c72ef"}, "conversations_sha256": {"dev": "2d31f1caba5cbcf1fed3a9d4a114ab03537b6701b4fb45e8e42d685cf6ee9479", "test": "c630c71c353fae8f83c231cbfb4e76c72a90ad60fbd8c8c2b2dc7bee6fedb12c"}}

Indexing the corpus took 6.2 s.

## Retrieval

**recall@5, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 51 | 0.070 | -0.002 | 0.154 | 0.098 | 0.293 |
| multi_hop | 51 | 0.070 | -0.002 | 0.154 | 0.098 | 0.293 |
| auto | 51 | 0.070 | -0.002 | 0.154 | 0.098 | 0.293 |

**ndcg@10, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 51 | 0.020 | 0.001 | 0.041 | 0.056 | 0.169 |
| multi_hop | 51 | 0.020 | 0.001 | 0.041 | 0.060 | 0.169 |
| auto | 51 | 0.020 | 0.001 | 0.041 | 0.060 | 0.169 |

**all_evidence@5, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 51 | 0.078 | -0.039 | 0.196 | 0.344 | 1.000 |
| multi_hop | 51 | 0.078 | -0.039 | 0.196 | 0.344 | 1.000 |
| auto | 51 | 0.078 | -0.039 | 0.196 | 0.344 | 1.000 |

| mode | recall@5 | recall@10 | precision@5 | hit@5 | mrr@10 | ndcg@10 | all_evidence@5 | all_evidence@10 | path_f1 | path_exact | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.866 | 0.926 | 0.365 | 0.941 | 0.795 | 0.769 | 0.784 | 0.902 | 0.000 | 0.000 | 2.083 | 2.466 | 0 |
| vector | 0.779 | 0.894 | 0.290 | 0.882 | 0.605 | 0.635 | 0.686 | 0.824 | 0.000 | 0.000 | 3.219 | 3.565 | 0 |
| hybrid | 0.835 | 0.954 | 0.333 | 0.902 | 0.705 | 0.709 | 0.765 | 0.922 | 0.000 | 0.000 | 2.310 | 2.605 | 0 |
| local | 0.905 | 0.974 | 0.361 | 0.961 | 0.718 | 0.729 | 0.843 | 0.941 | 0.000 | 0.000 | 6.049 | 17.427 | 0 |
| multi_hop | 0.905 | 0.974 | 0.361 | 0.961 | 0.718 | 0.729 | 0.843 | 0.941 | 0.433 | 0.227 | 10.117 | 15.696 | 0 |
| auto | 0.905 | 0.974 | 0.361 | 0.961 | 0.718 | 0.729 | 0.843 | 0.941 | 0.180 | 0.091 | 5.111 | 11.463 | 0 |
| global | 0.810 | 0.817 | 0.302 | 0.882 | 0.684 | 0.655 | 0.725 | 0.745 | 0.000 | 0.000 | 3.636 | 4.448 | 0 |

recall@5 by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | multi_hop | auto | global |
|---|---|---|---|---|---|---|---|---|
| single_fact | 13 | 0.923 | 0.846 | 0.923 | 0.923 | 0.923 | 0.923 | 0.769 |
| two_hop | 12 | 0.875 | 0.750 | 0.833 | 0.917 | 0.917 | 0.917 | 0.792 |
| three_hop | 6 | 0.694 | 0.708 | 0.764 | 0.778 | 0.778 | 0.778 | 0.722 |
| alias | 6 | 1.000 | 0.833 | 0.833 | 1.000 | 1.000 | 1.000 | 1.000 |
| global | 5 | 0.700 | 0.300 | 0.600 | 0.900 | 0.900 | 0.900 | 0.700 |
| conflicting | 3 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 | 1.000 |
| temporal | 6 | 0.833 | 1.000 | 0.833 | 0.833 | 0.833 | 0.833 | 0.833 |
