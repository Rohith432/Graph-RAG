# Entity extraction

Code: `backend/graphrag/extraction/entities.py`, `backend/graphrag/nlp/`, merging in `backend/graphrag/graph/resolution.py`.

**Output per passage:** names exactly as written with position, one of nine types and a confidence; plus aliases the text itself
states ("Long Name (LN)", "X, formerly Y").

| | Offline | LLM |
|---|---|---|
| How | spaCy names, corrected by context rules (head nouns, job titles, technical spelling, table headers) | One call with the small model tier, ontology first and passage last |
| Checks | Rules drop dates, numbers, generic nouns | Type must be in the ontology; name must occur in the passage; alias quote must be verbatim |
| If it fails | - | The document fails visibly; it never falls back silently |

**How a type is decided offline (round 3).** Votes are added up: words in the name ("... Foods"), words around it, its role in the sentence (what is
"installed" is a product, who "resigned" is a person), table headers and the "kind" column of a record. The NER model's label for one word it has
never seen counts little. At the end, a type that is only a guess gives way to what the predicate needs: what somebody "teaches at" is an
organization. A name that looks like a person's is never changed this way.

Strict scores on the corpus: precision 0.73 -> 0.84, recall 0.82 -> 0.91 (practice data, so optimistic).

**Merging names into entities** favours precision, because a false merge corrupts many answers and a false split is visible.
Merged: identical normalised names, stated aliases, near-identical spellings, and a short form ("Acme" for "Acme Turbines") or
surname only when the same document gives the full name and exactly one candidate exists in the whole corpus. Everything else
stays separate and is offered as a *possible duplicate*. Similarity of meaning alone never merges.

**Cache key:** passage hash + extractor version (a hash of all rule files) or model + prompt hash + ontology version.

Results: [EVALUATION.md](EVALUATION.md). Known limits: each name is recorded once per passage; bare single-word names without
context are dropped; English only.
