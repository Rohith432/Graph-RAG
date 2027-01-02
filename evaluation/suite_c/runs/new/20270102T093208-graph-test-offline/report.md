# Evaluation: graph, suite heldout-c, test split

- Started 2027-01-02T09:31:59+00:00, took 8 s
- Commit `3b0e043335d27226d70b827d4a527d3eb531f7e8`
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "understand": true, "judge": true, "history_turns": 6, "conversation_days": 30, "max_facts": 50, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "892e8bb7bf61daafd7268c4f9753d73ee2d973495b3cba22e9ac3177e3f9b268", "graph_gold_sha256": "7ce9cc3558c51d785180607ac228ba572a649f843b6b57c8f21c78eb0e66cae6", "questions_sha256": {"test": "938591d9ea5ab6d79f04e6cc612300c190f725cbf416320c8628ed8f9785cfa0"}, "lists_sha256": {"test": "57a2990bd0ade5e6183064180f88626f83c77573cadd38f22c57caa2427eb347"}, "intents_sha256": {}, "conversations_sha256": {}}

Indexing the corpus took 7.1 s.

## Graph quality

| measure | precision | recall | f1 |
|---|---|---|---|
| entity_strict | 0.608 | 0.643 | 0.625 |
| relation_strict | 0.903 | 0.233 | 0.371 |
| entity_relaxed | 0.618 | 0.650 | 0.634 |
| relation_relaxed | 0.903 | 0.233 | 0.371 |
| entity_untyped | 0.837 | 0.885 | 0.861 |
| relation_untyped | 0.939 | 0.267 | 0.416 |

## Entity resolution

| clustering | precision | recall | f1 |
|---|---|---|---|
| system, pairwise | 1.000 | 0.774 | 0.873 |
| system, b_cubed | 1.000 | 0.887 | 0.940 |
| exact_name_baseline, pairwise | 1.000 | 0.673 | 0.804 |
| exact_name_baseline, b_cubed | 1.000 | 0.837 | 0.912 |

## Other

| measure | value |
|---|---|
| documents | 16 |
| relation_recall_when_both_names_are_in_the_sentence | 0.429 |
| negated_recall | 0.000 |
| other_relations_not_scored | 1 |
| provenance_coverage | 1.000 |
| scored_mentions | 195 |
| duplicate_entity_rate | 0.135 |
| planned_total | 5 |
| planned_asserted_as_fact | 0 |
| negated_total | 5 |
| negated_asserted_as_fact | 0 |
| rumour_total | 1 |
| rumour_asserted_as_fact | 0 |
| chunks | 102 |
| entities | 124 |
| assertions | 32 |
| integrity_problems | 0 |
| conflicts | 1 |
| communities | 9 |
