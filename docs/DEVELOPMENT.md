# Development guide

```bash
make setup     # Python and web dependencies, two local models, web build
make dev       # API on 127.0.0.1:8000, web page with live reload on 127.0.0.1:5173
make test      # backend and frontend tests: no network, no key
make check     # lint, tests, known vulnerabilities, index integrity
```

There is no CI by design: run `make check` before merging. It currently reports one Pillow advisory without a fixed release
(CVE-2026-137940); the affected function is not used.

- Start with [ARCHITECTURE.md](../ARCHITECTURE.md), then `backend/graphrag/interfaces.py` and `models.py`.
- Modules import those two files, never each other's internals. Only `app.py` wires them together.
- Changing the ontology, a prompt or a parser: bump its version, so old cache entries are not reused.
- Never call a model inside `Database.write()`: the token ledger would wait for that lock.
- Tune on the `dev` split only. The `test` split and public seeds 7 and 13 have been used once for the published results.
- Branches: `main` is stable; work on `feature/*` or `bugfix/*` and merge through a pull request.

**Another LLM provider:** add an adapter in `llm/providers.py`, its host to the allowlist and its models to `llm/models.json`.
**Another graph store:** implement `GraphStore` from `interfaces.py`; `backend/tests/test_graph.py` is its specification.
