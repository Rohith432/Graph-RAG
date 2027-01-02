# Graph-RAG

Ask questions across your own documents and get answers with a checkable quote for every claim. It builds a knowledge graph of
who and what your documents mention, uses it to connect facts that sit in different files, and shows each step.

Runs only on your computer. It works without an API key; with one, answers get better and text is sent to that provider.

```
"Where is the company that acquired Quillon headquartered?"

Answer: Ostmere (inferred by combining sources) [1][3]
  Step 1: Quillon Batteries was acquired by Meridian Power Group [1][2]
  Step 2: Meridian Power Group is headquartered in Ostmere [3][4]
```

## Does the graph help?

On 120 reserved HotpotQA questions, every passage needed for the answer was in the top five **85 to 88%** of the time, against
65 to 67% for keyword and vector search without the graph. On our held-out questions, answers covered more of the evidence when
extraction was done by a Claude model (0.45 vs 0.27).

**Without a key, expect search with quotes, not a reliable answerer.** On a new set of documents and messy questions the app fully answered 25 of
75, was wrong on 5 and declined 45, although search had usually found the evidence. Live LLM providers are implemented but **have not been
tested against the real services**. Full results and weaknesses: [EVALUATION.md](EVALUATION.md).

## It reads the question first

"when to Harvet suger cane" is searched as "When should you harvest sugarcane?", and once more with "cutting" if that is the word
in your documents. Spelling is repaired with the words of documents you may open, names it does not know are left alone, and a question in two parts
is answered in two steps. The page shows what was searched. With a key, a model may rephrase too; its version is used only if names, numbers
and negations survive.

## Run it

Needs Python 3.12 or newer, [uv](https://docs.astral.sh/uv/), Node 22, and for scans and `.doc` files Tesseract and LibreOffice.
The document sandbox needs Linux; other systems are untested.

```bash
make setup                     # once: dependencies, two local models (115 MB, hash-checked), web page
make run                       # prints http://127.0.0.1:8000/#token=...  Ctrl-C stops it
```

Open the printed link, add documents, ask. To use a provider, copy `.env.example` to `.env` and set `GRAPHRAG_PROVIDER` and its key.

```bash
.venv/bin/python -m graphrag.cli ingest path/to/folder
.venv/bin/python -m graphrag.cli ask "Who leads the project?"
make test                      # 954 backend and 57 web tests; no network or key needed
make backup                    # data/backups/<time>.tar
rm -rf data                    # remove everything you added
```

Docker files are included for local use but have not been built or run.

## What it does

- Reads PDF (also scanned), Word, PowerPoint, Excel, CSV, HTML, Markdown, JSON, XML, code and images.
- Extracts entities and relationships, each with its exact quote. Two names appearing together is never a relationship.
- Shows disagreements between documents instead of choosing one.
- Updates only what changed when you edit or delete a file.
- Keeps a conversation: follow-up questions, "remember that...", and questions back when something is unclear. Conversations stay on
  your computer, can be exported and deleted, and are never used as evidence.
- Lets you explore the graph, and see how long each step took and what was reused.
- Keeps access groups apart in answers, graph, counts and cache.

## Documentation

| | |
|---|---|
| Using it | [User guide](docs/USER_GUIDE.md) · [Privacy](PRIVACY.md) · [Security and known risks](SECURITY.md) · [Standards, self-assessed](STANDARDS.md) |
| How it works | [Architecture](ARCHITECTURE.md) · [Decisions](ARCHITECTURE_DECISIONS.md) · [Graph schema](GRAPH_SCHEMA.md) · [Entities](ENTITY_EXTRACTION.md) · [Relationships](RELATIONSHIP_EXTRACTION.md) · [Caching](CACHING_STRATEGY.md) · [Tokens](TOKEN_OPTIMIZATION.md) · [Prompts](PROMPTS.md) |
| Evidence | [Research](RESEARCH.md) · [Evaluation](EVALUATION.md) · [Experiments](EXPERIMENTS.md) |
| Working on it | [Development](docs/DEVELOPMENT.md) · [API](docs/API_CONTRACT.md) · [Agent workflow](MULTI_AGENT_WORKFLOW.md) · [Changelog](CHANGELOG.md) · [To do](TODO.md) |

No licence has been chosen yet, so others may not reuse the code. All runtime dependencies were selected for permissive licences.
