# Evaluation: lists, suite heldout-b, test split

- Started 2027-01-02T08:20:11+00:00, took 8 s
- Commit `7cd1880534331b7d714ec24505b8df5de8ee4bf9` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "history_turns": 6, "conversation_days": 30, "max_facts": 50, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "b72aa39215f98030894435d6bcc97fb250e2b1ff2f2c6be17a8e06bda7df6f6c", "graph_gold_sha256": "d4df5e88586f0312317b6303fd5cedbcba822cd07f2780936f7123440becfd49", "questions_sha256": {"test": "ac3630de5f1efa36499f6faf011a7bda734f55394e465ecf0ec69e69b75bb877"}, "lists_sha256": {"test": "c4259624019f9b9f7b96f16fd8a073bbfe6f87068b305597a3cba0202ad92b6c"}, "intents_sha256": {"test": "ce6ac2420e80c3c464265dc3ee9d6b5a81528823b3095bbc9833c6801840f386"}, "conversations_sha256": {"test": "ded77fa703094178bc5ebe2e0dc209afc1af9d6656f93ca295e021651606ae20"}}

Indexing the corpus took 7.1 s.

## Lists and counts

Item scores are pooled over the questions. Intervals are 95% bootstrap intervals over questions.

| form | questions | items | item_precision | item_recall | item_f1 | item_f1_low | item_f1_high | mean_f1_per_question | complete | complete_without_wrong_items | abstained |
|---|---|---|---|---|---|---|---|---|---|---|---|
| lists | 20 | 53 | 0.625 | 0.094 | 0.164 | 0.033 | 0.314 | 0.132 | 1 | 0 | 9 |

| form | questions | count_accuracy | low | high | abstained |
|---|---|---|---|---|---|
| counts | 10 | 0.000 | 0.000 | 0.000 | 7 |

| questions | p50_ms | p95_ms | access_leaks |
|---|---|---|---|
| all | 12.932 | 57.107 | 0 |
