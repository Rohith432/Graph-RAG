# Relationship extraction

Code: `backend/graphrag/extraction/relations.py` and `patterns.py`. Relations and directions: [GRAPH_SCHEMA.md](GRAPH_SCHEMA.md).

**The rule:** a relationship needs a sentence that states it. Two names in the same passage never make one; a test enforces this.

Each relationship holds source, relation, target (or a date), the words used, polarity, role and dates if stated, and the exact
quote with its position. A quote that is not in the passage, a wrong type pairing or an unknown name is rejected and counted.

| | Offline | LLM |
|---|---|---|
| How | Grammar rules over the dependency parse: verbs, passives, "X, CEO of Y", "its CEO", lists, table rows | One call with the small model tier, given the entity list |
| Skips | Plans, rumours, questions, "may", "would", and passages that give orders to an AI | Same, by instruction |
| Strength | Precise, free, private | Finds facts in freer prose |

**Conflicts.** Relations such as headquarters or CEO allow one value at a time. Different values become *disputed* and both are
cited. One replaces the other only when the text dates the change. Upload order never decides.

Known limits: a quote check proves the words exist, not that they support the claim; "we" and slide bullets need the document
title, which extractors do not get; implied facts need an LLM.
