# Evaluation: ablation, test split

- Started 2027-01-01T16:51:23+00:00, took 46 s
- Commit `fa8699fd50bac495a61b4633927c53e35ae1c699` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}}

Indexing the corpus took 6.0 s.

## Ablation: graph_leg

Same lexical and dense legs, with and without the graph: each challenger mode against 'hybrid'.

| variant | recall@5 | recall@10 | ndcg@10 | mrr@10 | all_evidence@5 | p50_ms | p95_ms |
|---|---|---|---|---|---|---|---|
| hybrid | 0.835 | 0.954 | 0.716 | 0.715 | 0.765 | 4.449 | 5.387 |
| local | 0.905 | 0.974 | 0.736 | 0.728 | 0.843 | 5.802 | 20.669 |
| multi_hop | 0.905 | 0.974 | 0.736 | 0.728 | 0.843 | 10.057 | 19.019 |
| auto | 0.905 | 0.974 | 0.736 | 0.728 | 0.843 | 7.315 | 14.708 |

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

## Ablation: ppr_damping



| variant | recall@5 | recall@10 | ndcg@10 | mrr@10 | all_evidence@5 | p50_ms | p95_ms |
|---|---|---|---|---|---|---|---|
| ppr_damping=0.3 | 0.905 | 0.974 | 0.736 | 0.728 | 0.843 | 4.893 | 11.444 |
| ppr_damping=0.5 | 0.905 | 0.974 | 0.736 | 0.728 | 0.843 | 4.878 | 9.496 |
| ppr_damping=0.7 | 0.905 | 0.974 | 0.738 | 0.729 | 0.843 | 5.039 | 9.474 |
| ppr_damping=0.85 | 0.905 | 0.974 | 0.736 | 0.727 | 0.843 | 5.258 | 7.528 |

## Ablation: resolution

The application's rules against merging identical names only, over the same extracted mentions.

| variant | pairwise_precision | pairwise_recall | pairwise_f1 | b_cubed_precision | b_cubed_recall | b_cubed_f1 |
|---|---|---|---|---|---|---|
| rules | 0.998 | 0.854 | 0.921 | 0.997 | 0.906 | 0.949 |
| exact names | 0.998 | 0.730 | 0.843 | 0.997 | 0.826 | 0.904 |

## Ablation: communities

Leiden and Louvain on the same projected relationship graph, five seeds each; quality is modularity.

| measure | value |
|---|---|
| nodes | 98 |
| edges | 151 |

| variant | modularity | communities | disconnected | ms |
|---|---|---|---|---|
| leiden | 0.647 | 9 | 0 | 1.212 |
| louvain | 0.641 | 8 | 0 | 2.943 |

## Ablation: embedder



| variant | recall@5 | recall@10 | ndcg@10 | mrr@10 | all_evidence@5 | p50_ms | p95_ms | ingest_seconds |
|---|---|---|---|---|---|---|---|---|
| minilm / vector | 0.779 | 0.894 | 0.635 | 0.605 | 0.686 | 3.541 | 8.151 | 6.283 |
| minilm / hybrid | 0.835 | 0.954 | 0.712 | 0.709 | 0.765 | 2.299 | 6.208 | 6.283 |
| minilm / auto | 0.905 | 0.974 | 0.731 | 0.722 | 0.843 | 9.997 | 35.325 | 6.283 |
| hashing / vector | 0.714 | 0.822 | 0.600 | 0.572 | 0.627 | 1.981 | 6.112 | 4.223 |
| hashing / hybrid | 0.851 | 0.886 | 0.694 | 0.678 | 0.784 | 2.308 | 2.581 | 4.223 |
| hashing / auto | 0.895 | 0.935 | 0.719 | 0.686 | 0.843 | 6.354 | 18.539 | 4.223 |

## Ablation: cache

Ingestion with the cache off, cold and warm; then each question asked twice with the cache on.

| measure | value |
|---|---|
| answer_cache_hits_on_second_pass | 60 |
| questions | 60 |
| answers_identical_with_and_without_cache | True |

| variant | seconds | p50_ms | p95_ms |
|---|---|---|---|
| ingest, cache off | 6.705 | - | - |
| ingest, cold cache | 5.322 | - | - |
| ingest, warm cache | 1.304 | - | - |
| query, off | - | 21.662 | 57.158 |
| query, first | - | 16.292 | 38.661 |
| query, second | - | 0.646 | 0.942 |

## Ablation: context_order

The same retrieved chunks handed to the generator in a different order.

| variant | abstained | citation_validity | citation_validity_n | containment | token_f1 | citation_recall | evidence_coverage | answer_words | exact_match | exact_match_n | citation_precision | citation_precision_n |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| ranked | 0.412 | 1.000 | 30 | 0.391 | 0.104 | 0.371 | 0.449 | 15.608 | 0.000 | 45 | 0.550 | 30 |
| reversed | 0.412 | 1.000 | 30 | 0.391 | 0.104 | 0.371 | 0.430 | 15.608 | 0.000 | 45 | 0.550 | 30 |
| document | 0.412 | 1.000 | 30 | 0.391 | 0.104 | 0.371 | 0.430 | 15.608 | 0.000 | 45 | 0.550 | 30 |
| shuffled | 0.412 | 1.000 | 30 | 0.391 | 0.104 | 0.371 | 0.430 | 15.608 | 0.000 | 45 | 0.550 | 30 |

**containment, difference from ranked** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| reversed | 51 | 0.000 | 0.000 | 0.000 | 1.000 | 1.000 |
| document | 51 | 0.000 | 0.000 | 0.000 | 1.000 | 1.000 |
| shuffled | 51 | 0.000 | 0.000 | 0.000 | 1.000 | 1.000 |
