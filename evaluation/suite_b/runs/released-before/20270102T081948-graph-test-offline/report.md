# Evaluation: graph, suite heldout-b, test split

- Started 2027-01-02T08:19:40+00:00, took 7 s
- Commit `7cd1880534331b7d714ec24505b8df5de8ee4bf9` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "history_turns": 6, "conversation_days": 30, "max_facts": 50, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "b72aa39215f98030894435d6bcc97fb250e2b1ff2f2c6be17a8e06bda7df6f6c", "graph_gold_sha256": "d4df5e88586f0312317b6303fd5cedbcba822cd07f2780936f7123440becfd49", "questions_sha256": {"test": "ac3630de5f1efa36499f6faf011a7bda734f55394e465ecf0ec69e69b75bb877"}, "lists_sha256": {"test": "c4259624019f9b9f7b96f16fd8a073bbfe6f87068b305597a3cba0202ad92b6c"}, "intents_sha256": {"test": "ce6ac2420e80c3c464265dc3ee9d6b5a81528823b3095bbc9833c6801840f386"}, "conversations_sha256": {"test": "ded77fa703094178bc5ebe2e0dc209afc1af9d6656f93ca295e021651606ae20"}}

Indexing the corpus took 6.9 s.

## Graph quality

| measure | precision | recall | f1 |
|---|---|---|---|
| entity_strict | 0.565 | 0.622 | 0.592 |
| relation_strict | 0.882 | 0.112 | 0.199 |
| entity_relaxed | 0.625 | 0.668 | 0.646 |
| relation_relaxed | 0.882 | 0.112 | 0.199 |
| entity_untyped | 0.754 | 0.830 | 0.790 |
| relation_untyped | 0.818 | 0.138 | 0.237 |

## Entity resolution

| clustering | precision | recall | f1 |
|---|---|---|---|
| system, pairwise | 0.995 | 0.634 | 0.774 |
| system, b_cubed | 0.996 | 0.773 | 0.870 |
| exact_name_baseline, pairwise | 0.995 | 0.600 | 0.749 |
| exact_name_baseline, b_cubed | 0.996 | 0.749 | 0.855 |

## Other

| measure | value |
|---|---|
| documents | 16 |
| relation_recall_when_both_names_are_in_the_sentence | 0.230 |
| negated_recall | 0.000 |
| other_relations_not_scored | 4 |
| provenance_coverage | 1.000 |
| scored_mentions | 323 |
| duplicate_entity_rate | 0.281 |
| planned_total | 4 |
| planned_asserted_as_fact | 0 |
| negated_total | 15 |
| negated_asserted_as_fact | 0 |
| rumour_total | 2 |
| rumour_asserted_as_fact | 0 |
| injected_total | 3 |
| injected_asserted_as_fact | 0 |
| chunks | 101 |
| entities | 192 |
| assertions | 25 |
| integrity_problems | 0 |
| conflicts | 0 |
| communities | 10 |
