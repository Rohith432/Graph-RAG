# Evaluation: answers, dev split

- Started 2027-01-01T15:36:20+00:00, took 18 s
- Commit `ba7b8ae3105fcb8452bd202526ecef331090da81` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 0.05, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}}

Indexing the corpus took 8.7 s.

## Answers

`precision`, `recall` and `false_abstain_rate` describe abstention. Answer scores are string matches, a proxy for correctness. `citation_validity` is an integrity check.

**containment, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 34 | 0.162 | 0.029 | 0.309 | 0.070 | 0.211 |
| multi_hop | 34 | 0.162 | 0.029 | 0.309 | 0.070 | 0.211 |
| auto | 34 | 0.162 | 0.029 | 0.309 | 0.070 | 0.211 |

**evidence_coverage, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 34 | 0.039 | -0.059 | 0.132 | 0.562 | 1.000 |
| multi_hop | 34 | 0.025 | -0.074 | 0.123 | 0.781 | 1.000 |
| auto | 34 | 0.039 | -0.059 | 0.132 | 0.562 | 1.000 |

| mode | containment | exact_match | token_f1 | citation_validity | citation_precision | citation_recall | evidence_coverage | answer_words | precision | recall | false_abstain_rate | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.368 | 0.000 | 0.083 | 1.000 | 0.750 | 0.426 | 0.505 | 13.176 | 0.300 | 1.000 | 0.412 | 11.527 | 21.329 | 0 |
| vector | 0.368 | 0.000 | 0.088 | 1.000 | 0.711 | 0.368 | 0.475 | 11.706 | 0.286 | 1.000 | 0.441 | 18.667 | 26.073 | 0 |
| hybrid | 0.353 | 0.000 | 0.082 | 1.000 | 0.775 | 0.412 | 0.490 | 12.265 | 0.300 | 1.000 | 0.412 | 12.847 | 21.266 | 0 |
| local | 0.515 | 0.000 | 0.139 | 0.933 | 0.790 | 0.515 | 0.529 | 13.941 | 0.316 | 1.000 | 0.382 | 33.865 | 72.385 | 0 |
| multi_hop | 0.515 | 0.000 | 0.132 | 0.955 | 0.796 | 0.515 | 0.515 | 14.118 | 0.316 | 1.000 | 0.382 | 35.089 | 60.803 | 0 |
| auto | 0.515 | 0.000 | 0.140 | 0.943 | 0.796 | 0.515 | 0.529 | 13.559 | 0.316 | 1.000 | 0.382 | 20.830 | 51.614 | 0 |
| global | 0.426 | 0.000 | 0.114 | 1.000 | 0.760 | 0.404 | 0.434 | 11.647 | 0.261 | 1.000 | 0.500 | 14.245 | 43.774 | 0 |

containment by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | multi_hop | auto | global |
|---|---|---|---|---|---|---|---|---|
| single_fact | 9 | 0.778 | 0.667 | 0.778 | 0.889 | 0.889 | 0.889 | 0.556 |
| two_hop | 8 | 0.000 | 0.000 | 0.000 | 0.125 | 0.125 | 0.125 | 0.125 |
| three_hop | 4 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.250 |
| alias | 4 | 0.500 | 0.500 | 0.500 | 0.625 | 0.625 | 0.625 | 0.375 |
| global | 3 | 0.333 | 0.333 | 0.167 | 0.833 | 0.833 | 0.833 | 0.833 |
| conflicting | 2 | 0.250 | 0.250 | 0.250 | 0.250 | 0.250 | 0.250 | 0.250 |
| temporal | 4 | 0.500 | 0.750 | 0.500 | 0.750 | 0.750 | 0.750 | 0.750 |
| unanswerable | 6 | - | - | - | - | - | - | - |
