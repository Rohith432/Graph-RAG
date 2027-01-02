# Evaluation: graph, dev split

- Started 2027-01-01T15:58:47+00:00, took 8 s
- Commit `65b643cbfc11f6c1923caeabe858eb1ff9ab61ca`
- Hardware: Intel(R) Xeon(R) Processor, 2 CPUs, 7.8 GB, Linux-6.18.44-fc-v5796-x86_64-with-glibc2.39
- Software: python 3.13.18, numpy 2.6.0, spacy 3.8.21, onnxruntime 1.32.0, networkx 3.7
- Generator `offline-extractive`, embedder `all-MiniLM-L6-v2-int8@afdb6f1a0e45+mean256`
- Settings: {"host": "127.0.0.1", "port": 8000, "provider": "offline", "model_small": "", "model_medium": "", "model_large": "", "embedder": "auto", "model_dir": "models", "max_upload_mb": 25, "max_pages": 500, "max_ocr_pages": 50, "max_chars": 5000000, "chunk_tokens": 220, "chunk_overlap_sentences": 1, "top_k": 10, "rrf_k": 60, "ppr_damping": 0.5, "ppr_passage_weight": 1.0, "max_seeds": 5, "max_hops": 3, "context_tokens": 6000, "abstain_dense": 0.3, "abstain_coverage": 0.34, "cache_max_mb": 512, "answer_ttl_s": 86400, "cache_enabled": true}
- Dataset SHA-256: {"sources_sha256": "2bc9a87b68a60643765d5f7dec436d172db8dc80e0ec8299d3742ef08025dc81", "graph_gold_sha256": "511d5eef075832fa4a635d47a48e374990ae2d87724a16119f75d784fdb48c6c", "questions_sha256": {"dev": "62b504a471f081b7cbf2bf414ab2d7121ff6777495a62a3d9c87e6009e487243", "test": "45f4793cfc9820e0fbeb3121678aecea1bfe084d69eaa0c146fa4ffa81b38032"}}

Indexing the corpus took 7.1 s.

## Graph quality

| measure | precision | recall | f1 |
|---|---|---|---|
| entity_strict | 0.836 | 0.933 | 0.882 |
| relation_strict | 1.000 | 0.432 | 0.603 |
| entity_relaxed | 0.856 | 0.942 | 0.897 |
| relation_relaxed | 1.000 | 0.432 | 0.603 |
| entity_untyped | 0.873 | 0.975 | 0.921 |
| relation_untyped | 0.952 | 0.476 | 0.635 |

## Entity resolution

| clustering | precision | recall | f1 |
|---|---|---|---|
| system, pairwise | 1.000 | 0.680 | 0.809 |
| system, b_cubed | 1.000 | 0.855 | 0.922 |
| exact_name_baseline, pairwise | 1.000 | 0.475 | 0.644 |
| exact_name_baseline, b_cubed | 1.000 | 0.750 | 0.857 |

## Other

| measure | value |
|---|---|
| documents | 8 |
| relation_recall_when_both_names_are_in_the_sentence | 0.689 |
| negated_recall | 0.111 |
| other_relations_not_scored | 3 |
| provenance_coverage | 1.000 |
| scored_mentions | 166 |
| duplicate_entity_rate | 0.150 |
| negated_total | 13 |
| negated_asserted_as_fact | 0 |
| rumour_total | 1 |
| rumour_asserted_as_fact | 0 |
| injected_total | 2 |
| injected_asserted_as_fact | 0 |
| chunks | 120 |
| entities | 175 |
| assertions | 84 |
| integrity_problems | 0 |
| conflicts | 0 |
| communities | 12 |
