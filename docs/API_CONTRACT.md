# HTTP API contract

Base `http://127.0.0.1:8000/api`. Every call except `GET /health` needs `X-GraphRAG-Token`. State-changing calls also
need a same-origin `Origin` (or none, for command-line clients). Shapes are the models in `backend/graphrag/models.py`.
Errors: RFC 9457 `application/problem+json`: `{type, title, status, detail}` (`detail` is the message to show) with 400/401/403/404/409/413/415/422, or 502 when the model provider fails. A document you may not see returns 404, never 403.

| Method and path | Body / query | Returns |
|---|---|---|
| GET /health | | `{status, version}` |
| GET /meta | | `{provider, models, embedder, entity_types, relations:[{name,description,functional,symmetric}], index_version, principal:{name,groups,is_admin}, counts:{documents,chunks,entities,assertions,conflicts}, sends_text_to_cloud, conversation_days}` |
| POST /documents | multipart `files` (1..20), `access_group` | 202 `{jobs:[Job]}` |
| GET /documents | `q` | `{documents:[DocumentRow]}` |
| GET /documents/{id} | | `{document, chunks:[Chunk]}` |
| GET /documents/{id}/deletion-preview | | `{entities_removed, entities_kept, assertions_removed, assertions_kept}` |
| DELETE /documents/{id} | | `{job: Job}` |
| POST /documents/{id}/reindex | | 202 `{job: Job}` |
| GET /jobs | `active=bool` | `{jobs:[Job]}` |
| GET /graph | `types`, `relations` (comma lists), `community`, `limit`=300 | `GraphView` |
| GET /graph/neighborhood/{entity_id} | `depth`=1..3, `limit` | `GraphView` |
| GET /entities | `q`, `type`, `limit` | `{entities:[Entity]}` |
| GET /entities/{id} | | `{entity, mentions:[{document_id,document_title,chunk_id,page,surface,context}], assertions:[Assertion], possible_same_as:[{entity,score,reason}]}` |
| GET /assertions/{id} | | `Assertion` with evidence |
| GET /conflicts | | `{conflicts:[Conflict]}` |
| GET /communities | `level` | `{communities:[Community]}` |
| GET /chunks/{id} | | `{chunk, document_title}` |
| POST /query | `{question (1..2000 chars), mode="auto", top_k=null, use_cache=true, conversation_id=null}` | `QueryResponse` |
| GET /conversations | | `{conversations:[Conversation]}` of the caller only |
| POST /conversations | `{title=""}` | 201 `Conversation` |
| GET /conversations/{id} | | `{conversation, turns:[Turn]}` |
| PATCH /conversations/{id} | `{title}` | `Conversation` |
| DELETE /conversations/{id} | | 204 |
| DELETE /conversations | | `{removed}`: all conversations and remembered facts of the caller |
| GET /conversations/export | | JSON download of the caller's conversations and facts |
| GET /memory | | `{facts:[UserFact]}` |
| POST /memory | `{text}` (1..500 chars) | 201 `UserFact` |
| DELETE /memory/{id} | | 204 |
| GET /cache/stats | (admin) | `Cache.stats()` |
| GET /cache/entries | `stage`, `limit` (admin) | `{entries:[...]}` metadata only |
| DELETE /cache | `stage` (admin) | `{removed}` |
| GET /usage | (admin) | `{totals:{...}, by_task:[...], by_model:[...], recent:[...]}` |

`Job = {id, kind, document_id, filename, status: queued|running|done|failed|skipped, stage, progress 0..1, error, detail:{timings_ms:{stage:ms}, cache_hits:{stage:n}, counts}, created_at, updated_at}`. Readers who cannot see every document get only `counts` in `detail`.

`DocumentRow = {id, filename, title, media_type, size_bytes, access_group, doc_date, metadata, warnings, chunk_count, entity_count, assertion_count, created_at, updated_at}`

`GraphView = {nodes:[{id,name,type,degree,community_id,mention_count}], edges:[{id,source,target,relation,confidence,support,status}], truncated: bool}`. Literal-valued assertions are not edges; they appear on the entity page.

### Conversations
Without `conversation_id`, `POST /query` is a single question and nothing is stored. With it, the message is classified, rewritten into a
standalone question if it depends on earlier turns, searched again under the caller's current groups, answered, and stored. Earlier
answers help to understand a question and are never evidence. `QueryResponse.turn.rewrite.standalone` shows what was searched.
Gates other than `question` (small talk, app help, remember, recall, forget, feedback) answer without searching; their `Answer.generator`
is `"app"` and they have no citations. A turn whose documents were deleted or are out of reach has `answer: null` and `withheld`.
