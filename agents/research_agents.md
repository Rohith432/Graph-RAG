# Research agents (Phase 1, run 2027-01-01)

Eight agents ran in parallel, each with its own domain and no sight of the others' work. All used the medium-tier model.
Token counts are those reported by the agent runtime (total per agent; input/output split is not reported).

| ID | Domain | Output | Tokens |
|---|---|---|---|
| R1 | GraphRAG architectures | research/notes/R1-architectures.md | 99,130 |
| R2 | Academic papers | research/notes/R2-papers.md | 80,354 |
| R3 | Knowledge graph construction | research/notes/R3-knowledge-graph.md | 69,326 |
| R4 | Graph databases (with a real micro-benchmark) | research/notes/R4-graph-databases.md | 108,169 |
| R5 | Retrieval and evaluation | research/notes/R5-retrieval-evaluation.md | 70,761 |
| R6 | Caching and tokens | research/notes/R6-caching-tokens.md | 82,362 |
| R7 | Security | research/notes/R7-security.md | 73,355 |
| R8 | Tooling (with install and timing checks) | research/notes/R8-tooling.md | 89,097 |

Second round (2027-01-02), for conversations and standards: report in `research/reports/conversation-and-standards.md`.

| ID | Domain | Output | Tokens |
|---|---|---|---|
| C1 | Intent classification | research/notes/C-intent_classification.md | 75,473 |
| C2 | Conversation memory | research/notes/C-conversation_memory.md | 73,936 |
| C3 | System prompts | research/notes/C-system_prompts.md | 79,077 |
| C4 | Applicable standards | research/notes/C-applicable_standards.md | 84,897 |
| C5 | Report writer | research/reports/conversation-and-standards.md | 88,864 |

Known limit: most web pages were read through a summarising fetch tool, so figures quoted from papers should be re-checked
against the originals before being published elsewhere.

## Contradictions found and how they were settled
- GraphRAG's claimed wins versus independent re-evaluations: kept plain hybrid retrieval as a first-class mode and benchmark both (D8).
- Kuzu still installs, but is archived: not used (D2). Two package names for its fork: only `ladybug` is current.
- R1 suggested NetworkX for everything; R4 and R8 independently saw poor Leiden output from NetworkX: use graspologic-native (D7).
- spaCy vectors versus MiniLM: R8's check showed weak separation for spaCy vectors, so MiniLM is the default (D13).
