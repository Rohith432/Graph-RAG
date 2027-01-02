# Relationship extraction

Code: `backend/graphrag/extraction/relations.py` (grammar), `patterns.py` (word lists) and `records.py` (tables, JSON records, lists). Relations and directions: [GRAPH_SCHEMA.md](GRAPH_SCHEMA.md).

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

**How the offline rules work (round 3).**
1. *Frames.* Each verb or noun lists the relations it can state and where the two names stand ("X acquired Y", "Y was acquired by X"). The
   ontology's type pairs are the filter. The lists come from general English, not from the corpus.
2. *Phrases.* "Forty of the Atlas racks", "a protocol called Atlas" and "the help of Atlas" stand for Atlas. A "which" clause that cannot be about
   the nearest name is tried on the name above it. "Bought A in 2014 and B in 2018" gives two facts with their own dates.
3. *Coreference* inside a paragraph: "it", "the robot", "both", "I" after "I'm Mira", "we" on a page about one organization. When two names of
   the same type could be meant, nothing is stated.
4. *Layout.* Table rows, JSON and YAML records, "Fact; Value" tables, "Maintainers" above a list, "Mira Okafor (Acme)", timed programmes.
   Rows with the status "planned" or similar are skipped.
5. *Denials.* "Refused to join", "has nothing to do with", "holds no stake in", and a short answer ("It did not.", "Is ...? No.").

**Measured** (strict, offline; [log](experiments/extraction_tuning.json)):

| | Precision before -> after | Recall before -> after |
|---|---|---|
| 8 documents tuned on earlier | 1.00 -> 1.00 | 0.43 -> 0.55 |
| 16 other documents (practice data now) | 1.00 -> 1.00 | 0.19 -> 0.62 |
| Fold 2 before it was analysed | 1.00 -> 0.96 | 0.23 -> 0.27 |
| 30 fresh passages, first run | 0.90 -> 0.89 | 0.37 -> 0.47 |

The last two rows are the honest ones: on unseen text, expect about half of the stated facts. Denied facts: 0.08 -> 0.46 on the corpus. Cost: about
2.5 ms per 200 words after parsing, plus 6 ms in entity extraction.

Known limits: a quote check proves the words exist, not that they support the claim; the title must name its subject in a way the
offline rules recognise ("Helios Handbook" alone does not show what Helios is); implied facts, facts spread over
several paragraphs, speakers of a transcript, and free phrasing ("swallowed", "runs engineering") need an LLM.
