# Data schema

Two SQLite files in `data/`: `graphrag.db` (source of truth, defined in `backend/graphrag/schema.sql`) and `cache.db`
(safe to delete). Uploaded originals are in `data/files/` under generated names.

| Group | Tables |
|---|---|
| Documents | `documents`, `chunks`, `chunks_fts` (keyword index), `chunk_vectors` |
| Extraction (input to the graph) | `raw_extractions` |
| Graph (derived) | `entities`, `mentions`, `assertions`, `evidence`, `possible_same_as`, `merge_log`, `entity_vectors` |
| Communities (derived, per permission scope) | `communities` |
| Operations | `jobs`, `usage_ledger`, `audit_log`, `principals`, `meta` |

`meta.index_version` rises by one with every committed index change and is part of every retrieval and answer cache key.
Chunk ids derive from document id and content, so unchanged passages keep their id when a document is edited.
