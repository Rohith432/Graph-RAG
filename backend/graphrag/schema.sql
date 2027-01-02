-- System of record (see docs/DATA_SCHEMA.md). Cache lives in a separate file (cache.db).
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS documents(
  id TEXT PRIMARY KEY, filename TEXT NOT NULL, title TEXT NOT NULL, media_type TEXT NOT NULL,
  sha256 TEXT NOT NULL, size_bytes INTEGER NOT NULL, access_group TEXT NOT NULL DEFAULT 'default',
  doc_date TEXT, metadata_json TEXT NOT NULL DEFAULT '{}', parser TEXT, parser_version TEXT,
  stored_path TEXT, warnings_json TEXT NOT NULL DEFAULT '[]',
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
  UNIQUE(sha256, access_group));
CREATE TABLE IF NOT EXISTS chunks(
  id TEXT PRIMARY KEY, document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  ordinal INTEGER NOT NULL, text TEXT NOT NULL, sha256 TEXT NOT NULL, page INTEGER, page_end INTEGER,
  section TEXT, kind TEXT NOT NULL DEFAULT 'text', token_count INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS chunks_doc ON chunks(document_id, ordinal);
CREATE VIRTUAL TABLE IF NOT EXISTS chunks_fts USING fts5(text, chunk_id UNINDEXED, tokenize='porter unicode61');
CREATE TABLE IF NOT EXISTS chunk_vectors(chunk_id TEXT PRIMARY KEY REFERENCES chunks(id) ON DELETE CASCADE,
  model TEXT NOT NULL, dim INTEGER NOT NULL, vector BLOB NOT NULL); -- float32 little-endian, L2-normalised
CREATE TABLE IF NOT EXISTS entity_vectors(entity_id TEXT PRIMARY KEY REFERENCES entities(id) ON DELETE CASCADE,
  model TEXT NOT NULL, dim INTEGER NOT NULL, vector BLOB NOT NULL);

-- Raw extraction output per chunk: the ground truth the graph is derived from.
CREATE TABLE IF NOT EXISTS raw_extractions(
  chunk_id TEXT PRIMARY KEY REFERENCES chunks(id) ON DELETE CASCADE,
  entities_json TEXT NOT NULL, relations_json TEXT NOT NULL); -- EntityExtraction / RelationExtraction

-- Derived graph. A pure function of raw_extractions, so incremental == full rebuild.
CREATE TABLE IF NOT EXISTS entities(id TEXT PRIMARY KEY, type TEXT NOT NULL, name TEXT NOT NULL,
  norm_name TEXT NOT NULL, aliases_json TEXT NOT NULL DEFAULT '[]');
CREATE INDEX IF NOT EXISTS entities_norm ON entities(norm_name);
CREATE TABLE IF NOT EXISTS mentions(id TEXT PRIMARY KEY, entity_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  chunk_id TEXT NOT NULL REFERENCES chunks(id) ON DELETE CASCADE, document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  surface TEXT NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL, confidence REAL NOT NULL, extractor TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS mentions_entity ON mentions(entity_id);
CREATE INDEX IF NOT EXISTS mentions_chunk ON mentions(chunk_id);
CREATE INDEX IF NOT EXISTS mentions_doc ON mentions(document_id);
CREATE TABLE IF NOT EXISTS assertions(id TEXT PRIMARY KEY, subject_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  relation TEXT NOT NULL, raw_predicate TEXT NOT NULL, object_id TEXT REFERENCES entities(id) ON DELETE CASCADE, object_literal TEXT,
  polarity TEXT NOT NULL DEFAULT 'positive', role TEXT, valid_from TEXT, valid_to TEXT,
  status TEXT NOT NULL DEFAULT 'active', confidence REAL NOT NULL);
CREATE INDEX IF NOT EXISTS assertions_s ON assertions(subject_id, relation);
CREATE INDEX IF NOT EXISTS assertions_o ON assertions(object_id, relation);
CREATE TABLE IF NOT EXISTS evidence(id TEXT PRIMARY KEY, assertion_id TEXT NOT NULL REFERENCES assertions(id) ON DELETE CASCADE,
  chunk_id TEXT NOT NULL REFERENCES chunks(id) ON DELETE CASCADE, document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
  quote TEXT NOT NULL, start INTEGER NOT NULL, end INTEGER NOT NULL, confidence REAL NOT NULL, extractor TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS evidence_assertion ON evidence(assertion_id);
CREATE INDEX IF NOT EXISTS evidence_doc ON evidence(document_id);
CREATE INDEX IF NOT EXISTS evidence_chunk ON evidence(chunk_id);
CREATE TABLE IF NOT EXISTS possible_same_as(access_group TEXT NOT NULL, a_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  b_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE, score REAL NOT NULL, reason TEXT NOT NULL,
  PRIMARY KEY(access_group, a_id, b_id));
CREATE TABLE IF NOT EXISTS merge_log(access_group TEXT NOT NULL, entity_id TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
  surface TEXT NOT NULL, method TEXT NOT NULL, score REAL NOT NULL, reason TEXT NOT NULL);

-- Communities are computed per permission scope from the graph that scope can see.
CREATE TABLE IF NOT EXISTS communities(id TEXT PRIMARY KEY, scope_key TEXT NOT NULL, level INTEGER NOT NULL, parent_id TEXT,
  title TEXT NOT NULL, summary TEXT NOT NULL, summary_kind TEXT NOT NULL, entity_ids_json TEXT NOT NULL,
  evidence_ids_json TEXT NOT NULL, content_hash TEXT NOT NULL, graph_version INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS communities_scope ON communities(scope_key, level);

CREATE TABLE IF NOT EXISTS jobs(id TEXT PRIMARY KEY, kind TEXT NOT NULL, document_id TEXT, filename TEXT, principal TEXT NOT NULL,
  access_group TEXT NOT NULL DEFAULT 'default', status TEXT NOT NULL, stage TEXT, progress REAL NOT NULL DEFAULT 0, error TEXT,
  detail_json TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS usage_ledger(id INTEGER PRIMARY KEY, ts TEXT NOT NULL, task TEXT NOT NULL, agent TEXT, provider TEXT NOT NULL,
  model TEXT NOT NULL, input_tokens INTEGER NOT NULL, cached_tokens INTEGER NOT NULL, cache_write_tokens INTEGER NOT NULL,
  output_tokens INTEGER NOT NULL, cost_usd REAL, retries INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS audit_log(id INTEGER PRIMARY KEY, ts TEXT NOT NULL, principal TEXT NOT NULL, action TEXT NOT NULL,
  object_id TEXT, outcome TEXT NOT NULL, count INTEGER); -- never text, quotes, questions or filenames
CREATE TABLE IF NOT EXISTS principals(name TEXT PRIMARY KEY, token_sha256 TEXT NOT NULL UNIQUE, groups_json TEXT NOT NULL,
  is_admin INTEGER NOT NULL DEFAULT 0);

-- Conversations belong to one principal. Stored answers are withheld when a document they rest on is deleted or out of reach.
CREATE TABLE IF NOT EXISTS conversations(id TEXT PRIMARY KEY, principal TEXT NOT NULL, title TEXT NOT NULL DEFAULT '',
  created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS conversations_owner ON conversations(principal, updated_at);
CREATE TABLE IF NOT EXISTS turns(id TEXT PRIMARY KEY, conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
  ordinal INTEGER NOT NULL, question TEXT NOT NULL, standalone TEXT NOT NULL, intent_json TEXT NOT NULL, rewrite_json TEXT,
  focus_json TEXT NOT NULL DEFAULT '[]', answer_json TEXT, withheld TEXT, created_at TEXT NOT NULL,
  UNIQUE(conversation_id, ordinal));
-- No foreign key to documents on purpose: the row must outlive the document long enough to withhold the answer.
CREATE TABLE IF NOT EXISTS turn_documents(turn_id TEXT NOT NULL REFERENCES turns(id) ON DELETE CASCADE, document_id TEXT NOT NULL,
  PRIMARY KEY(turn_id, document_id));
CREATE INDEX IF NOT EXISTS turn_documents_doc ON turn_documents(document_id);
CREATE TABLE IF NOT EXISTS user_facts(id TEXT PRIMARY KEY, principal TEXT NOT NULL, text TEXT NOT NULL, created_at TEXT NOT NULL, expires_at TEXT);
CREATE INDEX IF NOT EXISTS user_facts_owner ON user_facts(principal);
