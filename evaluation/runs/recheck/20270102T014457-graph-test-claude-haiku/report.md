# Evaluation: graph, test split

- Started 2027-01-02T01:44:52+00:00, took 5 s
- Commit `5ca1ef39de02642a0b1a3e372778a3bfb8c504f7` with uncommitted changes
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}}

Indexing the corpus took 4.0 s.

## Graph quality

| measure | precision | recall | f1 |
|---|---|---|---|
| entity_strict | 0.911 | 0.930 | 0.920 |
| relation_strict | 0.965 | 0.363 | 0.527 |
| entity_relaxed | 0.921 | 0.936 | 0.928 |
| relation_relaxed | 0.976 | 0.367 | 0.534 |
| entity_untyped | 0.951 | 0.970 | 0.960 |
| relation_untyped | 0.910 | 0.419 | 0.574 |

## Entity resolution

| clustering | precision | recall | f1 |
|---|---|---|---|
| system, pairwise | 0.999 | 0.902 | 0.948 |
| system, b_cubed | 0.997 | 0.935 | 0.965 |
| exact_name_baseline, pairwise | 0.999 | 0.774 | 0.872 |
| exact_name_baseline, b_cubed | 0.997 | 0.854 | 0.920 |

## Other

| measure | value |
|---|---|
| documents | 16 |
| relation_recall_when_both_names_are_in_the_sentence | 0.591 |
| negated_recall | 0.133 |
| other_relations_not_scored | 13 |
| provenance_coverage | 1.000 |
| scored_mentions | 372 |
| duplicate_entity_rate | 0.103 |
| negated_total | 22 |
| negated_asserted_as_fact | 0 |
| planned_total | 10 |
| planned_asserted_as_fact | 1 |
| rumour_total | 2 |
| rumour_asserted_as_fact | 0 |
| chunks | 120 |
| entities | 119 |
| assertions | 116 |
| integrity_problems | 0 |
| conflicts | 1 |
| communities | 10 |
