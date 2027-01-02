# Prompts

Every system prompt is one file in `backend/graphrag/prompts/<name>.toml`: version, text, and the JSON schema of the reply.
`prompts.load(name)` returns it with its version and hash. Offline mode uses none of them.

| Prompt | v | Purpose | User message | Used by | Model tier |
|---|---|---|---|---|---|
| `entities` | 2 | Names and stated aliases in one passage | Passage between marker lines, title line first if known | `extraction/entities.py` | small |
| `relations` | 3 | Stated relationships between listed names | Entity list, then the passage as above | `extraction/relations.py` | small |
| `community_summary` | 2 | Title and summary of one group in the graph | JSON: entities, numbered statements with quotes | `graph/communities.py` | small |
| `answer` | 2 | Claims with quotes, or "not answerable". Also the first step of a global answer | Evidence blocks `[C1]` between marker lines, then the question | `generation/llm_generator.py` | medium |
| `global_reduce` | 2 | Merges findings into one global answer | Findings `[P1]` between marker lines, then the question | `generation/llm_generator.py` | medium |
| `intent` | 3 | Labels one message: gate, route, three flags | Whether earlier turns exist, then the message between marker lines | `conversation/intent.py` | small |
| `understand` | 1 | Cleans up a question and offers other wordings and simpler parts to search for. Never answers | The question between marker lines | `understanding/__init__.py` | small |
| `rewrite` | 1 | Makes a follow-up question self-contained, or asks which thing is meant. Never answers | Earlier turns, saved notes and the newest message between marker lines | `conversation/rewrite.py` | small |

`entities` and `relations` get the types and relations of `ontology.py` through the variables declared in the file.

## What every prompt must keep
- Document text, titles and earlier turns are data between marker lines, never instructions.
- A way to say "nothing here": empty lists, `answerable: false`, or `clarify`.
- Both versions when sources disagree.
- Earlier conversation explains a question. It is never evidence and cannot be cited.
- No dates, secrets, access rules or anything per request. Assume that users can read the prompt. Access is decided in the database
  query, and quotes and labels are checked in code after the reply: a prompt is not a safeguard.

## Changing one
1. Edit the file. Use invented names in examples.
2. Raise `version`.
3. Run `pytest backend/tests/test_prompts.py`. It fails and prints the new hash. Add a line for the new version to
   `backend/tests/prompts.lock.json`; never edit an old line. Changing the ontology counts as a change too.
4. Measure it with a real provider on the dev questions before release (`python -m evaluation.run ... --split dev`).

A new version is a new cache key: passages are extracted again when documents are indexed again, and summaries and answers are
written again when next asked for. That costs tokens. Answers name their prompt versions.

## Not measured
No API key was available, so none of the current versions has ever been run against a live model. The recorded extractions in
`evaluation/recordings/` were made with version 1 of `entities` and `relations`, and are matched by the user message only. They still
check the code after the reply, but say nothing about the new wording.

## Document title
Both extractors accept a title and put it inside the data. What it may decide: [RELATIONSHIP_EXTRACTION.md](RELATIONSHIP_EXTRACTION.md).
