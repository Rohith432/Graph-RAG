# Evaluation: answers, test split

- Started 2027-01-01T16:49:45+00:00, took 18 s
- Commit `fa8699fd50bac495a61b4633927c53e35ae1c699` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}}

Indexing the corpus took 10.2 s.

## Answers

`precision`, `recall` and `false_abstain_rate` describe abstention. Answer scores are string matches, a proxy for correctness. `citation_validity` is an integrity check.

**containment, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 51 | 0.046 | -0.059 | 0.157 | 0.508 | 1.000 |
| multi_hop | 51 | 0.039 | -0.059 | 0.157 | 0.727 | 1.000 |
| auto | 51 | 0.046 | -0.059 | 0.157 | 0.508 | 1.000 |

**evidence_coverage, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 51 | 0.069 | -0.029 | 0.173 | 0.239 | 0.718 |
| multi_hop | 51 | 0.069 | -0.029 | 0.173 | 0.239 | 0.718 |
| auto | 51 | 0.069 | -0.029 | 0.173 | 0.239 | 0.718 |

| mode | containment | exact_match | token_f1 | citation_validity | citation_precision | citation_recall | evidence_coverage | answer_words | precision | recall | false_abstain_rate | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.228 | 0.000 | 0.056 | 1.000 | 0.521 | 0.235 | 0.245 | 10.922 | 0.229 | 0.889 | 0.529 | 6.918 | 15.894 | 0 |
| vector | 0.248 | 0.000 | 0.059 | 1.000 | 0.568 | 0.245 | 0.255 | 10.431 | 0.216 | 0.889 | 0.569 | 8.801 | 17.553 | 0 |
| hybrid | 0.248 | 0.000 | 0.059 | 1.000 | 0.562 | 0.255 | 0.265 | 11.294 | 0.229 | 0.889 | 0.529 | 7.230 | 15.577 | 0 |
| local | 0.293 | 0.000 | 0.069 | 1.000 | 0.552 | 0.297 | 0.333 | 14.882 | 0.258 | 0.889 | 0.451 | 12.763 | 31.985 | 0 |
| multi_hop | 0.287 | 0.000 | 0.064 | 1.000 | 0.554 | 0.304 | 0.333 | 15.373 | 0.258 | 0.889 | 0.451 | 18.033 | 35.776 | 0 |
| auto | 0.293 | 0.000 | 0.069 | 1.000 | 0.554 | 0.304 | 0.333 | 14.882 | 0.258 | 0.889 | 0.451 | 15.151 | 34.298 | 0 |
| global | 0.283 | 0.000 | 0.071 | 1.000 | 0.566 | 0.294 | 0.314 | 13.039 | 0.242 | 0.889 | 0.490 | 10.970 | 38.421 | 0 |

containment by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | multi_hop | auto | global |
|---|---|---|---|---|---|---|---|---|
| single_fact | 13 | 0.231 | 0.231 | 0.231 | 0.231 | 0.231 | 0.231 | 0.231 |
| two_hop | 12 | 0.167 | 0.250 | 0.250 | 0.417 | 0.417 | 0.417 | 0.417 |
| three_hop | 6 | 0.000 | 0.000 | 0.000 | 0.333 | 0.333 | 0.333 | 0.333 |
| alias | 6 | 0.500 | 0.500 | 0.500 | 0.167 | 0.167 | 0.167 | 0.167 |
| global | 5 | 0.325 | 0.325 | 0.325 | 0.392 | 0.325 | 0.392 | 0.292 |
| conflicting | 3 | 0.333 | 0.333 | 0.333 | 0.333 | 0.333 | 0.333 | 0.333 |
| temporal | 6 | 0.167 | 0.167 | 0.167 | 0.167 | 0.167 | 0.167 | 0.167 |
| unanswerable | 9 | - | - | - | - | - | - | - |
