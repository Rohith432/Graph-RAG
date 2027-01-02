PY := .venv/bin/python

.PHONY: setup models web run dev test lint check backup

setup: ## install locked dependencies and build the web page
	uv sync --frozen
	cd frontend && npm ci
	$(MAKE) models web

models: ## download the embedding model (hashes are pinned)
	$(PY) scripts/fetch_models.py

web:
	cd frontend && npm run build

run: ## http://127.0.0.1:8000
	$(PY) -m graphrag.cli serve

dev: ## API on 8000 and the Vite server on 5173; Ctrl-C stops both
	@trap 'kill 0' EXIT INT TERM; $(PY) -m graphrag.cli serve --dev & cd frontend && npm run dev & wait

test:
	$(PY) -m pytest
	cd frontend && npm test

lint:
	$(PY) -m ruff check .
	$(PY) -m ruff format --check .
	cd frontend && npx tsc --noEmit

check: lint test ## everything, including known vulnerabilities (needs the network)
	$(PY) -m pip_audit --skip-editable
	cd frontend && npm audit
	$(PY) -m graphrag.cli validate

backup: ## data/backups/<time>.tar
	@mkdir -p -m 700 data/backups
	$(PY) -m graphrag.cli backup data/backups/$$(date +%Y%m%d-%H%M%S).tar
