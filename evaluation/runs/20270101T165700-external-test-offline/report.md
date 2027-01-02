# Evaluation: external, test split

- Started 2027-01-01T16:49:14+00:00, took 466 s
- Commit `fa8699fd50bac495a61b4633927c53e35ae1c699` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}}

## hotpotqa

60 questions, 600 passages, seed 13, CC BY-SA 4.0, indexed in 150.5 s. File SHA-256 `3ad9c0bcbf93f41d7004ca6007049c904d2605046b314a2f7ecfb379c64cba6d`.

### Retrieval

**recall@5, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.117 | 0.058 | 0.175 | 0.001 | 0.001 |
| auto | 60 | 0.125 | 0.067 | 0.183 | 0.000 | 0.001 |

**ndcg@10, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.034 | 0.015 | 0.055 | 0.001 | 0.001 |
| auto | 60 | 0.035 | 0.017 | 0.056 | 0.000 | 0.000 |

**all_evidence@5, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.217 | 0.100 | 0.333 | 0.000 | 0.001 |
| auto | 60 | 0.233 | 0.117 | 0.350 | 0.001 | 0.001 |

| mode | recall@5 | recall@10 | precision@5 | hit@5 | mrr@10 | ndcg@10 | all_evidence@5 | all_evidence@10 | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.792 | 0.925 | 0.317 | 0.950 | 0.869 | 0.798 | 0.633 | 0.850 | 6.552 | 7.999 | 0 |
| vector | 0.783 | 0.917 | 0.323 | 0.967 | 0.854 | 0.791 | 0.600 | 0.850 | 8.760 | 13.707 | 0 |
| hybrid | 0.817 | 0.942 | 0.333 | 0.983 | 0.857 | 0.819 | 0.650 | 0.883 | 4.211 | 8.110 | 0 |
| local | 0.933 | 0.975 | 0.380 | 1.000 | 0.860 | 0.853 | 0.867 | 0.950 | 14.002 | 40.390 | 0 |
| auto | 0.942 | 0.975 | 0.383 | 1.000 | 0.861 | 0.854 | 0.883 | 0.950 | 15.785 | 47.393 | 0 |

recall@5 by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | auto |
|---|---|---|---|---|---|---|
| bridge | 50 | 0.770 | 0.750 | 0.780 | 0.920 | 0.930 |
| comparison | 10 | 0.900 | 0.950 | 1.000 | 1.000 | 1.000 |

### Answers

`precision`, `recall` and `false_abstain_rate` describe abstention. Answer scores are string matches, a proxy for correctness. `citation_validity` is an integrity check.

**containment, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.000 | -0.067 | 0.067 | 1.000 | 1.000 |
| auto | 60 | 0.000 | -0.067 | 0.067 | 1.000 | 1.000 |

**evidence_coverage, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.017 | -0.042 | 0.083 | 0.795 | 1.000 |
| auto | 60 | 0.017 | -0.042 | 0.083 | 0.795 | 1.000 |

| mode | containment | exact_match | token_f1 | citation_validity | citation_precision | citation_recall | evidence_coverage | answer_words | precision | recall | false_abstain_rate | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.150 | 0.000 | 0.022 | 1.000 | 0.750 | 0.175 | 0.175 | 13.900 | 0.000 | 0.000 | 0.633 | 9.573 | 29.175 | 0 |
| vector | 0.150 | 0.000 | 0.025 | 1.000 | 0.697 | 0.167 | 0.167 | 14.867 | 0.000 | 0.000 | 0.633 | 10.760 | 31.554 | 0 |
| hybrid | 0.133 | 0.000 | 0.022 | 1.000 | 0.720 | 0.167 | 0.167 | 14.233 | 0.000 | 0.000 | 0.633 | 16.104 | 31.831 | 0 |
| local | 0.133 | 0.000 | 0.020 | 1.000 | 0.750 | 0.183 | 0.183 | 14.650 | 0.000 | 0.000 | 0.650 | 20.085 | 55.903 | 0 |
| auto | 0.133 | 0.000 | 0.020 | 1.000 | 0.750 | 0.183 | 0.183 | 14.650 | 0.000 | 0.000 | 0.650 | 25.142 | 68.021 | 0 |

containment by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | auto |
|---|---|---|---|---|---|---|
| bridge | 50 | 0.140 | 0.120 | 0.120 | 0.120 | 0.120 |
| comparison | 10 | 0.200 | 0.300 | 0.200 | 0.200 | 0.200 |

## musique

60 questions, 1151 passages, seed 13, CC BY 4.0, indexed in 295.0 s. File SHA-256 `98ed4e21d3076532f6388d42320fb809599c63a0d8dffca8ece5e41922be6b46`.

### Retrieval

**recall@5, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.072 | 0.003 | 0.144 | 0.059 | 0.119 |
| auto | 60 | 0.072 | 0.003 | 0.144 | 0.059 | 0.119 |

**ndcg@10, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.053 | 0.024 | 0.083 | 0.001 | 0.002 |
| auto | 60 | 0.053 | 0.024 | 0.083 | 0.001 | 0.002 |

**all_evidence@5, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 60 | 0.183 | 0.083 | 0.300 | 0.003 | 0.007 |
| auto | 60 | 0.183 | 0.083 | 0.300 | 0.003 | 0.007 |

| mode | recall@5 | recall@10 | precision@5 | hit@5 | mrr@10 | ndcg@10 | all_evidence@5 | all_evidence@10 | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.464 | 0.551 | 0.253 | 0.883 | 0.749 | 0.525 | 0.100 | 0.150 | 3.155 | 4.083 | 0 |
| vector | 0.543 | 0.708 | 0.297 | 0.967 | 0.847 | 0.633 | 0.100 | 0.350 | 3.689 | 4.604 | 0 |
| hybrid | 0.501 | 0.628 | 0.277 | 0.950 | 0.807 | 0.581 | 0.083 | 0.250 | 3.628 | 4.574 | 0 |
| local | 0.574 | 0.715 | 0.310 | 0.883 | 0.800 | 0.634 | 0.267 | 0.417 | 12.271 | 20.907 | 0 |
| auto | 0.574 | 0.715 | 0.310 | 0.883 | 0.800 | 0.634 | 0.267 | 0.417 | 13.118 | 28.314 | 0 |

recall@5 by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | auto |
|---|---|---|---|---|---|---|
| 2_passages | 30 | 0.517 | 0.583 | 0.533 | 0.617 | 0.617 |
| 3_passages | 19 | 0.386 | 0.544 | 0.491 | 0.561 | 0.561 |
| 4_passages | 11 | 0.455 | 0.432 | 0.432 | 0.477 | 0.477 |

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
| local | 60 | 0.033 | 0.000 | 0.075 | 0.250 | 0.500 |
| auto | 60 | 0.033 | 0.000 | 0.075 | 0.250 | 0.500 |

| mode | containment | exact_match | token_f1 | citation_validity | citation_precision | citation_recall | evidence_coverage | answer_words | precision | recall | false_abstain_rate | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.000 | 0.000 | 0.002 | 1.000 | 0.400 | 0.014 | 0.014 | 2.083 | 0.000 | 0.000 | 0.917 | 7.462 | 18.645 | 0 |
| vector | 0.000 | 0.000 | 0.000 | 1.000 | 0.667 | 0.014 | 0.014 | 1.067 | 0.000 | 0.000 | 0.950 | 5.969 | 17.354 | 0 |
| hybrid | 0.000 | 0.000 | 0.002 | 1.000 | 0.400 | 0.014 | 0.014 | 1.833 | 0.000 | 0.000 | 0.917 | 7.733 | 19.508 | 0 |
| local | 0.033 | 0.000 | 0.011 | 1.000 | 0.519 | 0.047 | 0.047 | 5.200 | 0.000 | 0.000 | 0.850 | 26.924 | 47.724 | 0 |
| auto | 0.033 | 0.000 | 0.011 | 1.000 | 0.519 | 0.047 | 0.047 | 5.200 | 0.000 | 0.000 | 0.850 | 28.396 | 44.826 | 0 |

containment by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | auto |
|---|---|---|---|---|---|---|
| 2_passages | 30 | 0.000 | 0.000 | 0.000 | 0.067 | 0.067 |
| 3_passages | 19 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| 4_passages | 11 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
