# Evaluation: answers, suite heldout-c, test split

- Started 2027-01-02T09:32:19+00:00, took 144 s
- Commit `3b0e043335d27226d70b827d4a527d3eb531f7e8`
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "understand": true, "judge": true, "history_turns": 6, "conversation_days": 30, "max_facts": 50, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "892e8bb7bf61daafd7268c4f9753d73ee2d973495b3cba22e9ac3177e3f9b268", "graph_gold_sha256": "7ce9cc3558c51d785180607ac228ba572a649f843b6b57c8f21c78eb0e66cae6", "questions_sha256": {"test": "938591d9ea5ab6d79f04e6cc612300c190f725cbf416320c8628ed8f9785cfa0"}, "lists_sha256": {"test": "57a2990bd0ade5e6183064180f88626f83c77573cadd38f22c57caa2427eb347"}, "intents_sha256": {}, "conversations_sha256": {}}

Indexing the corpus took 7.0 s.

## Answers

`precision`, `recall` and `false_abstain_rate` describe abstention. Answer scores are string matches, a proxy for correctness. `citation_validity` is an integrity check.

**containment, difference from hybrid** (headline; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 75 | 0.000 | 0.000 | 0.000 | 1.000 | 1.000 |
| multi_hop | 75 | 0.000 | 0.000 | 0.000 | 1.000 | 1.000 |
| auto | 75 | 0.000 | -0.040 | 0.040 | 1.000 | 1.000 |

**evidence_coverage, difference from hybrid** (secondary; 95% paired bootstrap interval, sign-flip p, Holm-adjusted)

| system | n | difference | low | high | p | p_holm |
|---|---|---|---|---|---|---|
| local | 75 | -0.013 | -0.040 | 0.000 | 1.000 | 1.000 |
| multi_hop | 75 | -0.013 | -0.040 | 0.000 | 1.000 | 1.000 |
| auto | 75 | -0.013 | -0.067 | 0.027 | 1.000 | 1.000 |

| mode | containment | exact_match | token_f1 | citation_validity | citation_precision | citation_recall | evidence_coverage | answer_words | precision | recall | false_abstain_rate | p50_ms | p95_ms | access_leaks |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| keyword | 0.320 | 0.000 | 0.094 | 1.000 | 0.839 | 0.320 | 0.347 | 8.027 | 0.175 | 0.667 | 0.627 | 34.351 | 366.042 | 0 |
| vector | 0.333 | 0.000 | 0.095 | 1.000 | 0.790 | 0.333 | 0.360 | 8.987 | 0.185 | 0.667 | 0.587 | 110.752 | 552.567 | 0 |
| hybrid | 0.333 | 0.000 | 0.095 | 1.000 | 0.790 | 0.333 | 0.360 | 8.987 | 0.185 | 0.667 | 0.587 | 101.721 | 541.090 | 0 |
| local | 0.333 | 0.000 | 0.100 | 1.000 | 0.833 | 0.333 | 0.347 | 8.147 | 0.196 | 0.733 | 0.600 | 104.287 | 571.022 | 0 |
| multi_hop | 0.333 | 0.000 | 0.100 | 1.000 | 0.833 | 0.333 | 0.347 | 8.147 | 0.196 | 0.733 | 0.600 | 105.958 | 586.989 | 0 |
| auto | 0.333 | 0.000 | 0.100 | 1.000 | 0.833 | 0.333 | 0.347 | 8.293 | 0.196 | 0.733 | 0.600 | 117.093 | 584.152 | 0 |
| global | 0.320 | 0.000 | 0.099 | 0.976 | 0.815 | 0.331 | 0.353 | 8.813 | 0.185 | 0.667 | 0.587 | 93.401 | 605.999 | 0 |

containment by question type (small groups: descriptive only)

| type | questions | keyword | vector | hybrid | local | multi_hop | auto | global |
|---|---|---|---|---|---|---|---|---|
| single_fact | 50 | 0.340 | 0.360 | 0.360 | 0.360 | 0.360 | 0.340 | 0.360 |
| two_hop | 7 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.143 | 0.000 |
| three_hop | 2 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| alias | 4 | 0.500 | 0.500 | 0.500 | 0.500 | 0.500 | 0.500 | 0.250 |
| global | 4 | 0.250 | 0.250 | 0.250 | 0.250 | 0.250 | 0.250 | 0.250 |
| conflicting | 3 | 0.667 | 0.667 | 0.667 | 0.667 | 0.667 | 0.667 | 0.667 |
| temporal | 5 | 0.400 | 0.400 | 0.400 | 0.400 | 0.400 | 0.400 | 0.400 |
| unanswerable | 15 | - | - | - | - | - | - | - |
