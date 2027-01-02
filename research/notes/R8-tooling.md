# R8: Tooling (checked 2027-01-01, Linux, 2 CPU, Python 3.13, Node 22)

Evidence: **[primary-read]** = run here, or read from PyPI/npm JSON or the official page; [secondary], [unverified] as per protocol.

## 1. Embeddings and NLP with Hugging Face blocked  [primary-read]
Four sentence pairs (2 paraphrase, 2 unrelated), network namespace off. A smoke test, **not** a quality benchmark. Speed on short repeated sentences, indicative only.

| Option | Source | Cosine para / unrelated | sent/s | peak RSS |
|---|---|---|---|---|
| all-MiniLM-L6-v2 int8 ONNX, 384d | npm `context-fern-model@1.0.0` (23 MB model) | .70 .52 / -.03 .09 | ~460 | 170 MB |
| WordLlama 256d | weights inside PyPI wheel | .59 .25 / -.13 .00 | ~19,000 (different input length) | not measured |
| spaCy en_core_web_md vectors | GitHub release wheel | .89 .83 / .77 .55 (poor separation) | ~780 | 570 MB |

- MiniLM runs with `onnxruntime` + `tokenizers` only (mean pooling). Three unrelated npm publishers (`context-fern-model`, `@clay-design-system/embeddings`, `kontexta-reranker-model`) ship a byte-identical ONNX, SHA-256 `afdb6f1a0e45b715d0bb9b11772f032c399babd23bfc31fed1c170afc848bdb1`; `tokenizer.json` SHA-256 `da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0` matches in the two that ship it and `@maycombhq/embed-model`. Agreement suggests a common upstream (Xenova export); it was **not** checked against Hugging Face [unverified].
- These are third-party republications, Apache-2.0 as declared. Fetch with `npm pack --ignore-scripts`, extract into an empty dir, verify both hashes, never commit the weights.
- `kontexta-reranker-model@1.1.0` also has an ms-marco-MiniLM-L-6-v2 cross-encoder ONNX (91 MB; not tested).
- WordLlama needs `WordLlama.load(cache_dir=<package dir>, disable_download=True)`; the default call fails offline. Code is MIT; weights derive from Llama 2 / Phi-3 and no weights licence is stated. Avoid as default.
- spaCy md: use for NER/parsing (rough 20k words/s on repeated text), not embeddings.
- Blocked here: Hugging Face, Google Storage, the Chroma S3 bucket, TU Darmstadt, Playwright CDN (so fastembed cannot download models).

**Recommend:** embedder interface; MiniLM ONNX via an explicit `fetch-models` step; pure TF-IDF/hashing fallback (scikit-learn) so tests need no model.

## 2. Community detection  [primary-read]
- **`networkx` 3.7 `leiden_communities` gave bad output**: karate club 17-18 communities, modularity .29-.30 (unweighted: 34 singletons, -.05), against Louvain's 4 communities at .42-.44. Root cause not investigated. Do not use it.
- `graspologic-native` 1.3.1 (MIT, Rust wheel) Leiden: 4 communities, .419 unweighted; also offers `hierarchical_leiden`. **Recommended.**
- `igraph` (GPL) and `leidenalg` (GPL-3.0+): avoid. nx Louvain is the fallback (10k nodes/30k edges in 1.5 s).

## 3. Document parsing  [primary-read]
Round trip on tiny generated files worked: python-docx, python-pptx, openpyxl (create/read via markitdown), pypdf, pypdfium2, LibreOffice 24.2 `.doc`->`.docx` (0.6 s), Tesseract 5.3.4 on a 300 dpi page (0.6 s). pdfplumber found no table in a borderless one: table extraction is **not validated**.

- PDF: `pypdfium2` (BSD/Apache) for text and rasterising; if a page yields no text, OCR it. `pdfplumber` (MIT) only for tables. `pypdf` for metadata/encryption checks.
- **PyMuPDF is AGPL-3.0/commercial: exclude.**
- `markitdown` 0.1.10 (MIT) works but flattens away page/offset provenance and pulls magika/onnxruntime; use native libraries for citations.
- `docling` (MIT): dry run pulls torch 2.16 and CUDA packages, and its models are probably unreachable (unverified). Reject.
- Safety: openpyxl reports defusedxml active; use defusedxml for any XML you parse yourself. It does not cover python-docx/pptx (lxml) or zip bombs: cap upload size, zip entry count and expanded size. Run soffice and OCR as subprocesses with timeout and a private `-env:UserInstallation` profile, argument lists only.

## 4. Backend
- Jobs: FastAPI docs point heavy work away from `BackgroundTasks` [primary-read]. Without a broker [design judgement]: a `jobs` table in SQLite, one worker (process, not event loop) claiming rows atomically, heartbeat, requeue stale jobs at startup, cooperative cancel, idempotent stages.
- SSE: native `fastapi.sse.EventSourceResponse` (since 0.135), 15 s keep-alive, `Last-Event-ID` resume [primary-read]. Persist job events with increasing ids; `sse-starlette` not needed.
- SQLite [primary-read]: WAL gives concurrent readers with one writer; same host only; long readers can starve checkpoints. A WAL-reset corruption bug affects <=3.51.2; the venv has 3.55.0 (assert >=3.51.3 at startup). Per connection: `foreign_keys=ON`, `busy_timeout`, short `BEGIN IMMEDIATE` writes. FTS5 present (use for BM25). Plain `sqlite3` with numbered SQL migrations is enough [judgement]; NumPy brute-force vectors, no vector extension.

## 5. Browser graph  [primary-read; timings are software-GL headless Chromium]
| Library (licence MIT unless noted) | min / gzip KB | pan ms/frame at 500n/1.5k, 2k/6k, 5k/15k |
|---|---|---|
| Cytoscape 3.35.1 | 452/144 (+fcose 578/178) | 16, 16, 18 |
| vis-network 10.3.22 (Apache-2.0 OR MIT) | 657/156 | 16, 24, 66 |
| sigma 4.1.4 + graphology + FA2 | 467/119 | 66, 233, 595 |
| react-force-graph-2d 1.29.4 | 246/85 (React external) | not measured |

Sizes are decimal KB, esbuild. **Sigma is WebGL and SwiftShader penalises it; these numbers say nothing about its GPU performance.** Positions were preset: layout cost not measured. Recommend **Cytoscape.js**: rich styling/selectors/events, suits hundreds to a few thousand elements; cap the view (e.g. 500 nodes, expand on demand). `cytoscape-fcose` last released 2023.

## 6. Frontend
React 19 + Vite 8 + TypeScript. A React+Cytoscape build took 0.2 s, 204 KB gzip JS, `npm audit` 0 [primary-read]. **Pin TypeScript 6.0.3, not 7.1**: typescript-eslint 8.79 requires `<6.1.0` [primary-read]; the build test used 7.1.2, so re-verify on 6. Plain JS would save a build step but lose typed API contracts.

## 7. Tests, quality, benchmarks
- pytest, pytest-cov, hypothesis (MPL-2.0; chunk offsets, provenance quote is a substring), schemathesis (API fuzz), Playwright (use preinstalled `/opt/pw-browsers/chromium` via `executable_path`; CDN blocked), vitest. All installed; only Playwright was exercised.
- ruff (lint+format), mypy, pip-audit, `npm audit`, gitleaks 8.30.1 binary (MIT; feature-complete, security fixes only) plus detect-secrets 1.5.0. On a fake two-key file gitleaks reported 1, detect-secrets flagged both kinds.
- pip-audit today: only Pillow 13.0.0, CVE-2026-137940 (ImageMath divide crash; no fix version listed). Do not use ImageMath; recheck. en_core_web_md is not auditable.
- Benchmarks: pytest-benchmark for micro; a script for end-to-end that records commit, hardware, dataset, model hash, seed, median of >=3 runs. Publish only measured numbers.
- Licence scan of the test venv: igraph (installed only for testing) and `text-unidecode` (dual Artistic/GPL, via pytest-playwright, dev only). Not a full transitive audit.

## 8. Multi-agent and GitHub without Actions
- Anthropic's write-up [primary-read]: give each agent objective, output format, tools and boundaries; pass file references; multi-agent costs about 15x chat tokens and suits coding less than research. So: parallelise research/review and independently-owned modules behind fixed interfaces; one integrator commits.
- Gate locally: `make check` (ruff, mypy, pytest, vitest, build, gitleaks) plus pre-push hook via `core.hooksPath`; branch -> PR with pasted check output. No workflow files. GitHub user push protection is on by default for public repos and needs no Actions [primary-read]; hooks are bypassable, so rerun `make check` before merge.

## Pinned stack
Python: fastapi==0.170.9, uvicorn==0.58.0, pydantic==2.14.4, pydantic-settings==2.16.4, python-multipart==0.0.37, httpx==0.29.0, pypdfium2==5.16.1, pdfplumber==0.11.11, pypdf==7.4.2, python-docx==1.2.0, python-pptx==1.0.2, openpyxl==3.1.5, defusedxml==0.7.1, pytesseract==0.3.13, pillow==13.0.0, numpy==2.6.0, scikit-learn==1.10.0, networkx==3.7, graspologic-native==1.3.1, rapidfuzz==4.0.1, onnxruntime==1.32.0, tokenizers==0.23.3, spacy==3.8.21 + en_core_web_md 3.8.0.
Dev: pytest==9.2.0, pytest-cov==7.1.0, hypothesis==6.179.0, schemathesis==4.36.5, playwright==1.66.1, pytest-playwright==0.10.0, pytest-benchmark==5.3.1, ruff==0.17.8, mypy==2.5.0, pip-audit==2.10.1, detect-secrets==1.5.0. Lock with `uv lock`.
JS: react/react-dom 19.3.1, vite 8.4.6, @vitejs/plugin-react 6.4.0, typescript 6.0.3, cytoscape 3.35.1, cytoscape-fcose 2.2.0, vitest 5.1.2.

## Uncertainties / contradictions
- numpy 2.6 and scikit-learn 1.10 require Python >=3.12.
- The pinned set was installed together unpinned (latest); the lockfile and container build are untested.
- spaCy/MiniLM extraction or retrieval quality on project data: not measured.
