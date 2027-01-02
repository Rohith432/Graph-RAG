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

**"We" and the document title.** "We", "our", "the company / project / product" and bullets without a subject can stand for the one
organization, product or project that the title is about ("Acme Handbook").
- If the name stands earlier in the passage, the quote is widened back to it.
- If not, the quote stays the sentence itself and the relationship is marked `title_endpoint`. The graph keeps it only when the same
  document mentions that entity with the same type somewhere. Otherwise it is dropped and counted. No mention is invented.
  Such evidence has `origin: "title"`.
- Nothing is resolved when the title names two, was written about the name ("Audit of Acme"), somebody is quoted or named as the speaker,
  another organization could be meant, or a list stands under a heading such as "Planned".

On the development documents this changed no score: one relationship in the whole corpus comes from a title. It is meant for
handbooks and slides.

Known limits: a quote check proves the words exist, not that they support the claim; the title must name its subject in a way the
offline rules recognise ("Helios Handbook" alone does not show what Helios is); implied facts need an LLM.
