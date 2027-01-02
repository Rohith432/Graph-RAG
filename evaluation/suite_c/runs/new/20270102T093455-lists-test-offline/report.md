# Evaluation: lists, suite heldout-c, test split

- Started 2027-01-02T09:34:44+00:00, took 11 s
- Commit `3b0e043335d27226d70b827d4a527d3eb531f7e8`
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "understand": true, "judge": true, "history_turns": 6, "conversation_days": 30, "max_facts": 50, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "892e8bb7bf61daafd7268c4f9753d73ee2d973495b3cba22e9ac3177e3f9b268", "graph_gold_sha256": "7ce9cc3558c51d785180607ac228ba572a649f843b6b57c8f21c78eb0e66cae6", "questions_sha256": {"test": "938591d9ea5ab6d79f04e6cc612300c190f725cbf416320c8628ed8f9785cfa0"}, "lists_sha256": {"test": "57a2990bd0ade5e6183064180f88626f83c77573cadd38f22c57caa2427eb347"}, "intents_sha256": {}, "conversations_sha256": {}}

Indexing the corpus took 6.9 s.

## Lists and counts

Item scores are pooled over the questions. Intervals are 95% bootstrap intervals over questions.

| form | questions | items | item_precision | item_recall | item_f1 | item_f1_low | item_f1_high | mean_f1_per_question | complete | complete_without_wrong_items | abstained |
|---|---|---|---|---|---|---|---|---|---|---|---|
| lists | 12 | 42 | 0.957 | 0.524 | 0.677 | 0.340 | 0.865 | 0.475 | 4 | 3 | 3 |

| form | questions | count_accuracy | low | high | abstained |
|---|---|---|---|---|---|
| counts | 6 | 0.333 | 0.000 | 0.667 | 3 |

| questions | p50_ms | p95_ms | access_leaks |
|---|---|---|---|
| all | 60.804 | 774.722 | 0 |
