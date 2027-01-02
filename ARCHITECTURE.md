# Architecture

A single local process: FastAPI, one background worker thread, SQLite for the graph and a second SQLite file for the cache.
Reasons and rejected alternatives: [ARCHITECTURE_DECISIONS.md](ARCHITECTURE_DECISIONS.md).

## Indexing

```mermaid
flowchart LR
  F[File] --> V[Validate] --> P[Parse / OCR] --> C[Chunk]
  C --> E[Extract entities] --> R[Extract relationships]
  C --> M[Embed]
  R --> X[(Raw extractions)]
  M --> T
  X --> T{{One transaction}}
  T --> G[Resolve entities, build assertions and evidence, mark conflicts]
  G --> I[index_version + 1]
  I -. first read .-> L[Communities and summaries, per permission scope]
```

Slow work happens before the transaction. If anything fails, the previous index is untouched. Each slow stage is cached by
content, so editing one paragraph re-extracts one or two chunks.

## Answering

```mermaid
flowchart LR
  Q0[Typed question] --> Q[Repair spelling, rephrase, find other wordings] --> N[Link entities] --> D{Mode}
  N --> K[Keyword BM25]
  N --> W[Vector]
  N --> PR[PageRank over entities and chunks]
  D -->|multi-hop| H[Evidence paths]
  D -->|global| CO[Community ranking]
  K & W & PR & H & CO --> U[Reciprocal rank fusion] --> Z[Context] --> A[Generate] --> CK[Check every quote] --> O[Answer, or abstain]
```

| Mode | Uses |
|---|---|
| `keyword`, `vector`, `hybrid` | No graph. `hybrid` is the baseline every graph mode is measured against |
| `local` | Hybrid + PageRank from linked entities + their relationships |
| `multi_hop` | Local + explicit relationship paths, each step with its quote |
| `global` | Communities and their summaries, with cited evidence |
| `auto` | A small rule-based router; the trace says what it chose and why |

## Conversations

```mermaid
flowchart LR
  M[Message] --> I{Intent} -->|greeting, help, remember, recall, forget| R[Fixed reply]
  I -->|question| H{Depends on earlier turns?}
  H -->|yes| W[Rewrite as a full question, or ask back] --> S[Search again with current permissions]
  H -->|no| S --> A[Answer from this search only] --> T[(Store turn and the documents it rests on)]
```

Earlier answers help to understand a question and are never evidence. Facts are stored only when the user says "remember that...".

## Modules

| Package | Responsibility |
|---|---|
| `ingestion` | Validate, parse, OCR, chunk |
| `nlp`, `extraction` | Entities, stated aliases and relationships with quotes (offline rules or LLM) |
| `graph` | Entity resolution, assertions, conflicts, projection, communities |
| `retrieval` | Entity linking, search legs, paths, fusion, abstention signals |
| `generation` | Evidence packing, answers, citation checks |
| `conversation` | Intent, follow-up rewriting, stored turns and facts, chat service |
| `prompts` | Versioned system prompts and their output schemas |
| `llm` | Provider adapters, token ledger, prices |
| `understanding` | Spelling repair per permission scope, plain wording, other wordings, two-step questions |
| `cache`, `embeddings` | Content-addressed cache, embedding models |
| `security` | Tokens, access groups, Host/Origin checks, audit log |
| `pipeline`, `jobs`, `api`, `app`, `cli` | Orchestration and interfaces |

Modules depend on `interfaces.py` and `models.py`, and are wired together only in `app.py`.
