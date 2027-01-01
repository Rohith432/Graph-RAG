# Evaluation: answers, dev split

- Started 2027-01-01T15:19:25+00:00, took 7 s
- Commit `2bc14b5947428c4a53c938514a4fc61764a7e75e` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 0.05, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}}

Indexing the corpus took 3.6 s.

## Answers

`precision`, `recall` and `false_abstain_rate` describe abstention. Answer scores are string matches, a proxy for correctness. `citation_validity` is an integrity check.

**containment, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 34 | -0.010 | -0.147 | 0.132 | 1.000 | 1.000 |
| multi_hop | 34 | -0.069 | -0.221 | 0.083 | 0.467 | 1.000 |
| auto | 34 | -0.010 | -0.147 | 0.132 | 1.000 | 1.000 |

**evidence_coverage, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 34 | -0.076 | -0.186 | 0.025 | 0.203 | 0.609 |
| multi_hop | 34 | -0.076 | -0.206 | 0.049 | 0.285 | 0.609 |
| auto | 34 | -0.061 | -0.167 | 0.034 | 0.297 | 0.609 |

| mode | containment | exact_match | token_f1 | citation_validity | citation_precision | citation_recall | evidence_coverage | answer_words | precision | recall | false_abstain_rate | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.304 | 0.000 | 0.033 | 1.000 | 0.567 | 0.392 | 0.475 | 25.147 | 0.071 | 0.167 | 0.382 | 4.982 | 6.400 | 0 |
| vector | 0.304 | 0.000 | 0.037 | 1.000 | 0.583 | 0.333 | 0.395 | 18.147 | 0.158 | 0.500 | 0.471 | 5.874 | 7.142 | 0 |
| hybrid | 0.289 | 0.000 | 0.030 | 1.000 | 0.548 | 0.363 | 0.453 | 23.059 | 0.188 | 0.500 | 0.382 | 4.703 | 6.357 | 0 |
| local | 0.279 | 0.000 | 0.045 | 0.869 | 0.589 | 0.333 | 0.377 | 18.500 | 0.200 | 0.667 | 0.471 | 8.698 | 16.404 | 0 |
| multi_hop | 0.221 | 0.000 | 0.025 | 0.882 | 0.355 | 0.260 | 0.377 | 25.235 | 0.211 | 0.667 | 0.441 | 10.902 | 18.127 | 0 |
| auto | 0.279 | 0.000 | 0.043 | 0.878 | 0.524 | 0.319 | 0.392 | 20.471 | 0.200 | 0.667 | 0.471 | 7.045 | 13.801 | 0 |
| global | 0.431 | 0.000 | 0.016 | 0.275 | 0.031 | 0.248 | 0.542 | 119.794 | 0.000 | 0.000 | 0.059 | 6.775 | 10.420 | 0 |

containment by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | multi_hop | auto | global |
|---|---|---|---|---|---|---|---|---|
| single_fact | 9 | 0.667 | 0.667 | 0.667 | 0.667 | 0.444 | 0.667 | 0.333 |
| two_hop | 8 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.500 |
| three_hop | 4 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.250 |
| alias | 4 | 0.375 | 0.375 | 0.375 | 0.250 | 0.250 | 0.250 | 0.375 |
| global | 3 | 0.278 | 0.278 | 0.111 | 0.333 | 0.333 | 0.333 | 0.889 |
| conflicting | 2 | 0.500 | 0.500 | 0.500 | 0.250 | 0.250 | 0.250 | 0.750 |
| temporal | 4 | 0.250 | 0.250 | 0.250 | 0.250 | 0.250 | 0.250 | 0.250 |
| unanswerable | 6 | - | - | - | - | - | - | - |
