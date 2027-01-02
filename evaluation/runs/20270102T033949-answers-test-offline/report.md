# Evaluation: answers, test split

- Started 2027-01-02T03:39:34+00:00, took 15 s
- Commit `dd2f68beb6c7b0a7fb0870d1d22e17ec35e657dc` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "history_turns": 6, "conversation_days": 30, "max_facts": 50, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}, "intents_sha256": {"dev": "a006bffee46c4f4eb2160ad27099d7520799d8ca7d58b4d07aa08ec680184d85", "test": "86224d9b785ca2f14833d2d7863b76ff499ae1fab480dbf1b603eef31f3c72ef"}, "conversations_sha256": {"dev": "2d31f1caba5cbcf1fed3a9d4a114ab03537b6701b4fb45e8e42d685cf6ee9479", "test": "c630c71c353fae8f83c231cbfb4e76c72a90ad60fbd8c8c2b2dc7bee6fedb12c"}}

Indexing the corpus took 9.1 s.

## Answers

`precision`, `recall` and `false_abstain_rate` describe abstention. Answer scores are string matches, a proxy for correctness. `citation_validity` is an integrity check.

**containment, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 51 | 0.065 | -0.033 | 0.170 | 0.289 | 0.867 |
| multi_hop | 51 | 0.059 | -0.039 | 0.157 | 0.453 | 0.867 |
| auto | 51 | 0.065 | -0.033 | 0.170 | 0.289 | 0.867 |

**evidence_coverage, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 51 | 0.088 | -0.000 | 0.186 | 0.094 | 0.281 |
| multi_hop | 51 | 0.088 | -0.000 | 0.186 | 0.094 | 0.281 |
| auto | 51 | 0.088 | -0.000 | 0.186 | 0.094 | 0.281 |

| mode | containment | exact_match | token_f1 | citation_validity | citation_precision | citation_recall | evidence_coverage | answer_words | precision | recall | false_abstain_rate | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.208 | 0.000 | 0.051 | 1.000 | 0.479 | 0.216 | 0.225 | 11.294 | 0.229 | 0.889 | 0.529 | 6.418 | 8.795 | 0 |
| vector | 0.228 | 0.000 | 0.054 | 1.000 | 0.523 | 0.225 | 0.235 | 10.804 | 0.216 | 0.889 | 0.569 | 7.504 | 9.406 | 0 |
| hybrid | 0.228 | 0.000 | 0.054 | 1.000 | 0.521 | 0.235 | 0.245 | 11.667 | 0.229 | 0.889 | 0.529 | 6.554 | 8.154 | 0 |
| local | 0.293 | 0.000 | 0.068 | 1.000 | 0.552 | 0.297 | 0.333 | 15.235 | 0.258 | 0.889 | 0.451 | 12.281 | 22.336 | 0 |
| multi_hop | 0.287 | 0.000 | 0.063 | 1.000 | 0.554 | 0.304 | 0.333 | 15.725 | 0.258 | 0.889 | 0.451 | 15.388 | 24.421 | 0 |
| auto | 0.293 | 0.000 | 0.067 | 1.000 | 0.554 | 0.304 | 0.333 | 15.353 | 0.258 | 0.889 | 0.451 | 11.817 | 24.720 | 0 |
| global | 0.264 | 0.000 | 0.066 | 1.000 | 0.515 | 0.265 | 0.284 | 12.588 | 0.229 | 0.889 | 0.529 | 9.578 | 20.511 | 0 |

containment by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | multi_hop | auto | global |
|---|---|---|---|---|---|---|---|---|
| single_fact | 13 | 0.231 | 0.231 | 0.231 | 0.231 | 0.231 | 0.231 | 0.231 |
| two_hop | 12 | 0.167 | 0.250 | 0.250 | 0.417 | 0.417 | 0.417 | 0.333 |
| three_hop | 6 | 0.000 | 0.000 | 0.000 | 0.333 | 0.333 | 0.333 | 0.333 |
| alias | 6 | 0.333 | 0.333 | 0.333 | 0.167 | 0.167 | 0.167 | 0.167 |
| global | 5 | 0.325 | 0.325 | 0.325 | 0.392 | 0.325 | 0.392 | 0.292 |
| conflicting | 3 | 0.333 | 0.333 | 0.333 | 0.333 | 0.333 | 0.333 | 0.333 |
| temporal | 6 | 0.167 | 0.167 | 0.167 | 0.167 | 0.167 | 0.167 | 0.167 |
| unanswerable | 9 | - | - | - | - | - | - | - |
