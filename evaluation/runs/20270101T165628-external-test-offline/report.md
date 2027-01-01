# Evaluation: external, test split

- Started 2027-01-01T16:49:14+00:00, took 434 s
- Commit `fa8699fd50bac495a61b4633927c53e35ae1c699` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}}

## hotpotqa

60 questions, 600 passages, seed 7, CC BY-SA 4.0, indexed in 155.5 s. File SHA-256 `3ad9c0bcbf93f41d7004ca6007049c904d2605046b314a2f7ecfb379c64cba6d`.

### Retrieval

**recall@5, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.092 | 0.042 | 0.142 | 0.001 | 0.002 |
| auto | 60 | 0.092 | 0.042 | 0.142 | 0.001 | 0.002 |

**ndcg@10, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.037 | 0.020 | 0.055 | 0.000 | 0.000 |
| auto | 60 | 0.037 | 0.020 | 0.055 | 0.000 | 0.000 |

**all_evidence@5, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.183 | 0.083 | 0.283 | 0.001 | 0.002 |
| auto | 60 | 0.183 | 0.083 | 0.283 | 0.001 | 0.002 |

| mode | recall@5 | recall@10 | precision@5 | hit@5 | mrr@10 | ndcg@10 | all_evidence@5 | all_evidence@10 | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.775 | 0.900 | 0.310 | 0.967 | 0.880 | 0.796 | 0.583 | 0.800 | 3.090 | 7.285 | 0 |
| vector | 0.792 | 0.892 | 0.320 | 0.950 | 0.897 | 0.808 | 0.633 | 0.800 | 3.858 | 9.181 | 0 |
| hybrid | 0.825 | 0.942 | 0.330 | 0.983 | 0.858 | 0.811 | 0.667 | 0.883 | 3.318 | 6.677 | 0 |
| local | 0.917 | 0.975 | 0.367 | 0.983 | 0.862 | 0.847 | 0.850 | 0.950 | 11.981 | 23.644 | 0 |
| auto | 0.917 | 0.975 | 0.367 | 0.983 | 0.862 | 0.847 | 0.850 | 0.950 | 18.098 | 34.775 | 0 |

recall@5 by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | auto |
|---|---|---|---|---|---|---|
| bridge | 53 | 0.764 | 0.774 | 0.811 | 0.915 | 0.915 |
| comparison | 7 | 0.857 | 0.929 | 0.929 | 0.929 | 0.929 |

### Answers

`precision`, `recall` and `false_abstain_rate` describe abstention. Answer scores are string matches, a proxy for correctness. `citation_validity` is an integrity check.

**containment, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.033 | -0.033 | 0.100 | 0.625 | 1.000 |
| auto | 60 | 0.033 | -0.033 | 0.100 | 0.625 | 1.000 |

**evidence_coverage, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.042 | -0.008 | 0.100 | 0.250 | 0.500 |
| auto | 60 | 0.042 | -0.008 | 0.100 | 0.250 | 0.500 |

| mode | containment | exact_match | token_f1 | citation_validity | citation_precision | citation_recall | evidence_coverage | answer_words | precision | recall | false_abstain_rate | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.150 | 0.000 | 0.018 | 1.000 | 0.750 | 0.100 | 0.100 | 8.167 | 0.000 | 0.000 | 0.767 | 9.431 | 24.150 | 0 |
| vector | 0.117 | 0.000 | 0.016 | 1.000 | 0.818 | 0.083 | 0.083 | 5.617 | 0.000 | 0.000 | 0.817 | 7.894 | 25.043 | 0 |
| hybrid | 0.150 | 0.000 | 0.016 | 1.000 | 0.769 | 0.100 | 0.100 | 7.800 | 0.000 | 0.000 | 0.783 | 10.101 | 26.019 | 0 |
| local | 0.183 | 0.000 | 0.021 | 1.000 | 0.667 | 0.142 | 0.142 | 12.617 | 0.000 | 0.000 | 0.700 | 29.377 | 64.044 | 0 |
| auto | 0.183 | 0.000 | 0.021 | 1.000 | 0.667 | 0.142 | 0.142 | 12.617 | 0.000 | 0.000 | 0.700 | 30.294 | 51.919 | 0 |

containment by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | auto |
|---|---|---|---|---|---|---|
| bridge | 53 | 0.151 | 0.113 | 0.151 | 0.189 | 0.189 |
| comparison | 7 | 0.143 | 0.143 | 0.143 | 0.143 | 0.143 |

## musique

60 questions, 1100 passages, seed 7, CC BY 4.0, indexed in 260.8 s. File SHA-256 `98ed4e21d3076532f6388d42320fb809599c63a0d8dffca8ece5e41922be6b46`.

### Retrieval

**recall@5, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.035 | -0.014 | 0.086 | 0.211 | 0.421 |
| auto | 60 | 0.035 | -0.014 | 0.086 | 0.211 | 0.421 |

**ndcg@10, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.038 | 0.012 | 0.063 | 0.004 | 0.008 |
| auto | 60 | 0.038 | 0.012 | 0.063 | 0.004 | 0.008 |

**all_evidence@5, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.100 | 0.033 | 0.183 | 0.031 | 0.062 |
| auto | 60 | 0.100 | 0.033 | 0.183 | 0.031 | 0.062 |

| mode | recall@5 | recall@10 | precision@5 | hit@5 | mrr@10 | ndcg@10 | all_evidence@5 | all_evidence@10 | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.474 | 0.537 | 0.240 | 0.917 | 0.801 | 0.542 | 0.117 | 0.150 | 2.979 | 4.191 | 0 |
| vector | 0.582 | 0.685 | 0.300 | 0.950 | 0.824 | 0.642 | 0.217 | 0.350 | 4.075 | 5.485 | 0 |
| hybrid | 0.551 | 0.649 | 0.287 | 0.933 | 0.822 | 0.616 | 0.167 | 0.267 | 3.352 | 4.299 | 0 |
| local | 0.586 | 0.715 | 0.300 | 0.917 | 0.823 | 0.653 | 0.267 | 0.417 | 12.059 | 24.300 | 0 |
| auto | 0.586 | 0.715 | 0.300 | 0.917 | 0.823 | 0.653 | 0.267 | 0.417 | 11.815 | 22.447 | 0 |

recall@5 by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | auto |
|---|---|---|---|---|---|---|
| 2_passages | 31 | 0.532 | 0.677 | 0.613 | 0.677 | 0.677 |
| 3_passages | 22 | 0.439 | 0.485 | 0.515 | 0.530 | 0.530 |
| 4_passages | 7 | 0.321 | 0.464 | 0.393 | 0.357 | 0.357 |

### Answers

`precision`, `recall` and `false_abstain_rate` describe abstention. Answer scores are string matches, a proxy for correctness. `citation_validity` is an integrity check.

**containment, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.033 | 0.000 | 0.083 | 0.500 | 1.000 |
| auto | 60 | 0.033 | 0.000 | 0.083 | 0.500 | 1.000 |

**evidence_coverage, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.022 | -0.008 | 0.058 | 0.375 | 0.750 |
| auto | 60 | 0.022 | -0.008 | 0.058 | 0.375 | 0.750 |

| mode | containment | exact_match | token_f1 | citation_validity | citation_precision | citation_recall | evidence_coverage | answer_words | precision | recall | false_abstain_rate | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.000 | 0.000 | 0.003 | 1.000 | 0.333 | 0.017 | 0.017 | 3.383 | 0.000 | 0.000 | 0.900 | 6.817 | 17.181 | 0 |
| vector | 0.017 | 0.000 | 0.003 | 1.000 | 0.500 | 0.025 | 0.025 | 3.350 | 0.000 | 0.000 | 0.900 | 5.491 | 15.384 | 0 |
| hybrid | 0.000 | 0.000 | 0.001 | 1.000 | 0.500 | 0.025 | 0.025 | 5.000 | 0.000 | 0.000 | 0.900 | 6.933 | 17.034 | 0 |
| local | 0.033 | 0.000 | 0.008 | 1.000 | 0.611 | 0.047 | 0.047 | 5.017 | 0.000 | 0.000 | 0.850 | 25.294 | 45.167 | 0 |
| auto | 0.033 | 0.000 | 0.008 | 1.000 | 0.611 | 0.047 | 0.047 | 5.017 | 0.000 | 0.000 | 0.850 | 27.663 | 43.321 | 0 |

containment by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | auto |
|---|---|---|---|---|---|---|
| 2_passages | 31 | 0.000 | 0.032 | 0.000 | 0.032 | 0.032 |
| 3_passages | 22 | 0.000 | 0.000 | 0.000 | 0.045 | 0.045 |
| 4_passages | 7 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
