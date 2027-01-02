# Evaluation: graph, test split

- Started 2027-01-02T03:39:49+00:00, took 7 s
- Commit `dd2f68beb6c7b0a7fb0870d1d22e17ec35e657dc` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "history_turns": 6, "conversation_days": 30, "max_facts": 50, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}, "intents_sha256": {"dev": "a006bffee46c4f4eb2160ad27099d7520799d8ca7d58b4d07aa08ec680184d85", "test": "86224d9b785ca2f14833d2d7863b76ff499ae1fab480dbf1b603eef31f3c72ef"}, "conversations_sha256": {"dev": "2d31f1caba5cbcf1fed3a9d4a114ab03537b6701b4fb45e8e42d685cf6ee9479", "test": "c630c71c353fae8f83c231cbfb4e76c72a90ad60fbd8c8c2b2dc7bee6fedb12c"}}

Indexing the corpus took 6.1 s.

## Graph quality

| measure | precision | recall | f1 |
|---|---|---|---|
| entity_strict | 0.862 | 0.946 | 0.902 |
| relation_strict | 0.951 | 0.602 | 0.737 |
| entity_relaxed | 0.865 | 0.950 | 0.906 |
| relation_relaxed | 0.951 | 0.602 | 0.737 |
| entity_untyped | 0.905 | 0.993 | 0.947 |
| relation_untyped | 0.923 | 0.664 | 0.772 |

## Entity resolution

| clustering | precision | recall | f1 |
|---|---|---|---|
| system, pairwise | 0.998 | 0.860 | 0.924 |
| system, b_cubed | 0.997 | 0.909 | 0.951 |
| exact_name_baseline, pairwise | 0.998 | 0.730 | 0.843 |
| exact_name_baseline, b_cubed | 0.997 | 0.826 | 0.904 |

## Other

| measure | value |
|---|---|
| documents | 16 |
| relation_recall_when_both_names_are_in_the_sentence | 0.826 |
| negated_recall | 0.333 |
| other_relations_not_scored | 16 |
| provenance_coverage | 1.000 |
| scored_mentions | 402 |
| duplicate_entity_rate | 0.123 |
| negated_total | 22 |
| negated_asserted_as_fact | 0 |
| planned_total | 10 |
| planned_asserted_as_fact | 0 |
| rumour_total | 2 |
| rumour_asserted_as_fact | 0 |
| chunks | 120 |
| entities | 138 |
| assertions | 200 |
| integrity_problems | 0 |
| conflicts | 3 |
| communities | 13 |
