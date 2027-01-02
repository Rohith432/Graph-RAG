# Evaluation: answers, dev split

- Started 2027-01-01T15:59:07+00:00, took 11 s
- Commit `65b643cbfc11f6c1923caeabe858eb1ff9ab61ca` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}}

Indexing the corpus took 6.9 s.

## Answers

`precision`, `recall` and `false_abstain_rate` describe abstention. Answer scores are string matches, a proxy for correctness. `citation_validity` is an integrity check.

**containment, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 34 | 0.054 | -0.049 | 0.162 | 0.438 | 1.000 |
| multi_hop | 34 | 0.054 | -0.049 | 0.162 | 0.438 | 1.000 |
| auto | 34 | 0.054 | -0.049 | 0.162 | 0.438 | 1.000 |

**evidence_coverage, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 34 | -0.054 | -0.147 | 0.020 | 0.375 | 1.000 |
| multi_hop | 34 | -0.054 | -0.147 | 0.020 | 0.375 | 1.000 |
| auto | 34 | -0.054 | -0.147 | 0.020 | 0.375 | 1.000 |

| mode | containment | exact_match | token_f1 | citation_validity | citation_precision | citation_recall | evidence_coverage | answer_words | precision | recall | false_abstain_rate | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.368 | 0.000 | 0.079 | 1.000 | 0.667 | 0.412 | 0.520 | 13.324 | 0.316 | 1.000 | 0.382 | 5.932 | 9.331 | 0 |
| vector | 0.397 | 0.000 | 0.087 | 1.000 | 0.643 | 0.397 | 0.534 | 12.647 | 0.316 | 1.000 | 0.382 | 7.250 | 10.831 | 0 |
| hybrid | 0.368 | 0.000 | 0.081 | 1.000 | 0.667 | 0.397 | 0.520 | 12.794 | 0.316 | 1.000 | 0.382 | 6.027 | 10.041 | 0 |
| local | 0.422 | 0.000 | 0.129 | 0.841 | 0.706 | 0.392 | 0.466 | 11.235 | 0.316 | 1.000 | 0.382 | 13.529 | 31.055 | 0 |
| multi_hop | 0.422 | 0.000 | 0.129 | 0.841 | 0.706 | 0.392 | 0.466 | 11.235 | 0.316 | 1.000 | 0.382 | 15.857 | 31.528 | 0 |
| auto | 0.422 | 0.000 | 0.129 | 0.841 | 0.706 | 0.392 | 0.466 | 11.235 | 0.316 | 1.000 | 0.382 | 13.702 | 31.386 | 0 |
| global | 0.436 | 0.000 | 0.118 | 1.000 | 0.700 | 0.392 | 0.466 | 11.794 | 0.300 | 1.000 | 0.412 | 12.392 | 27.846 | 0 |

containment by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | multi_hop | auto | global |
|---|---|---|---|---|---|---|---|---|
| single_fact | 9 | 0.778 | 0.778 | 0.778 | 0.889 | 0.889 | 0.889 | 0.889 |
| two_hop | 8 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| three_hop | 4 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| alias | 4 | 0.500 | 0.500 | 0.500 | 0.625 | 0.625 | 0.625 | 0.500 |
| global | 3 | 0.333 | 0.333 | 0.333 | 0.444 | 0.444 | 0.444 | 0.444 |
| conflicting | 2 | 0.250 | 0.250 | 0.250 | 0.250 | 0.250 | 0.250 | 0.250 |
| temporal | 4 | 0.500 | 0.750 | 0.500 | 0.500 | 0.500 | 0.500 | 0.750 |
| unanswerable | 6 | - | - | - | - | - | - | - |
