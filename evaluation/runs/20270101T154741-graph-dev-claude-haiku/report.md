# Evaluation: graph, dev split

- Started 2027-01-01T15:47:36+00:00, took 5 s
- Commit `ba7b8ae3105fcb8452bd202526ecef331090da81` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}}

Indexing the corpus took 4.3 s.

## Graph quality

| measure | precision | recall | f1 |
|---|---|---|---|
| entity_strict | 0.895 | 0.925 | 0.910 |
| relation_strict | 0.967 | 0.330 | 0.492 |
| entity_relaxed | 0.919 | 0.942 | 0.930 |
| relation_relaxed | 0.967 | 0.330 | 0.492 |
| entity_untyped | 0.935 | 0.967 | 0.951 |
| relation_untyped | 0.941 | 0.381 | 0.542 |

## Entity resolution

| clustering | precision | recall | f1 |
|---|---|---|---|
| system, pairwise | 1.000 | 0.805 | 0.892 |
| system, b_cubed | 1.000 | 0.914 | 0.955 |
| exact_name_baseline, pairwise | 1.000 | 0.573 | 0.728 |
| exact_name_baseline, b_cubed | 1.000 | 0.814 | 0.898 |

## Other

| measure | value |
|---|---|
| documents | 8 |
| relation_recall_when_both_names_are_in_the_sentence | 0.578 |
| negated_recall | 0.000 |
| other_relations_not_scored | 4 |
| provenance_coverage | 1.000 |
| scored_mentions | 155 |
| duplicate_entity_rate | 0.095 |
| negated_total | 13 |
| negated_asserted_as_fact | 0 |
| rumour_total | 1 |
| rumour_asserted_as_fact | 0 |
| injected_total | 2 |
| injected_asserted_as_fact | 0 |
| chunks | 120 |
| entities | 119 |
| assertions | 116 |
| integrity_problems | 0 |
| conflicts | 1 |
| communities | 10 |
