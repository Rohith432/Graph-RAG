# Development agents: shared rules

Read first: `project/PROJECT_BRIEF.md`, `agents/communication_protocol.md`, `backend/graphrag/{models,interfaces,ontology,config,db}.py`,
`backend/graphrag/schema.sql`. Read research notes only where your task names them.

1. Edit only the paths you own. The shared contract files above are read-only: if one is wrong or insufficient, work around it
   minimally and report the change you need.
2. Python: `/home/claude/graph-rag/.venv/bin/python` (run from the repo root). Do not install packages or run git writes.
   Lint with `.venv/bin/ruff check` and `ruff format` on your own files.
3. Put your tests in `backend/tests/test_<area>.py`. They must run with no network and no API key, using temp directories.
   Run only your own tests; other modules are being written at the same time and may be missing, so stub them through the interfaces.
4. Keep code small and direct. No speculative options, no dead code, no frameworks. Comments explain constraints, not syntax.
5. Document text is untrusted. Never log document text, questions, quotes or keys.
6. Never claim something works unless you ran it. Report measured numbers only.
7. Two CPUs are shared by all agents: keep test runs short.
8. Final message: the protocol short report (under 300 words). Do not paste code. Use a private scratch folder /tmp/<your task id>, never /tmp directly.

| ID | Role | Owns |
|---|---|---|
| D1 | System architect (done by the orchestrator) | models, interfaces, ontology, config, db, schema.sql, docs/API_CONTRACT.md |
| D2 | Ingestion | `backend/graphrag/ingestion/` |
| D3 | Entity extraction | `backend/graphrag/extraction/entities.py`, `backend/graphrag/nlp/` |
| D4 | Relationship extraction | `backend/graphrag/extraction/relations.py`, `extraction/patterns.py` |
| D5 | Knowledge graph | `backend/graphrag/graph/` |
| D6 | Retrieval | `backend/graphrag/retrieval/` |
| D7 | LLM and generation | `backend/graphrag/llm/`, `backend/graphrag/generation/` |
| D8 | Caching, embeddings, token tracking | `backend/graphrag/cache/`, `backend/graphrag/embeddings/`, `scripts/fetch_models.py` |
| D9 | Backend | `backend/graphrag/{pipeline,jobs,app,cli}.py`, `backend/graphrag/api/`, `backend/graphrag/security/` |
| D10 | Frontend | `frontend/` |
| D11 | Evaluation | `evaluation/` |
| D12 | Security testing (after integration) | `backend/tests/test_security*.py`, `SECURITY.md` |
| D13 | QA and performance (after integration) | `backend/tests/test_integration*.py`, `evaluation/perf.py` |

## Round 3 (offline quality, from 2027-01-02)
- The `test` split of `evaluation/` has been used and is now practice data: improvers may read and run both splits of it.
- New held-out data (suite B) is written in `/home/claude/heldout-b`, outside the repository. Only its author opens that folder. Nobody else
  reads, lists or runs it. It is moved into the repository after the code is frozen.
- Prefer causes that appear several times and in different documents. Never add names or phrases specific to a corpus.
- Each improver writes a fresh check of its own in other domains after freezing its code, reports the first-run result, and leaves it as is.
