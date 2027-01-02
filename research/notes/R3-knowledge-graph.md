# R3: Knowledge-graph construction (2027-01-01)

Evidence tags: [primary-read] = source page opened (through a summarising fetch tool, not line by line); [unverified] = my background knowledge or design judgment.

## Findings
- **Extraction style.** EDC runs open LLM extraction, writes relation definitions, then canonicalises by embedding search plus LLM check, against a fixed or self-growing schema. It costs several LLM calls per example and canonicalises relations only, not entities. On two small-schema datasets the unrefined version trailed prior methods [primary-read].
- **GraphRAG baseline.** Microsoft GraphRAG merges entities by identical title and type, relationships by endpoint pair, then summarises descriptions [primary-read]. Endpoint-only merging loses the predicate, so it is unsuitable for conflict detection [unverified].
- **Offline.** spaCy offers EntityRuler (gazetteers/patterns) and DependencyMatcher (needs a parser) [primary-read]. Local check: spaCy 3.8.21 resolves from wheels on Python 3.13 (dry run only), and the en_core_web_sm 3.8.0 GitHub release URL returns 200. Install and accuracy: not measured.
- **Entity matching.** On six pairwise benchmarks GPT-4 was competitive with fine-tuned matchers, but no single prompt was best; blocking was not evaluated in the part read [primary-read].
- **Deterministic dedup (Graphiti code).** Exact normalised-name match first; fuzzy match (3-gram MinHash, Jaccard >= 0.9) only for names passing length/entropy gates (6 chars or 2 tokens; entropy 1.5); ambiguous cases go to an LLM [primary-read].
- **Over-merge.** Connected-components clustering can chain unrelated records and collapsed F1 to near zero on some datasets; vetoes and re-scoring representatives helped, but not when the matcher was imprecise [primary-read, preprint].
- **Temporal.** Zep keeps event time (valid_at, invalid_at) and system time (created_at, expired_at). An LLM finds contradictions; the old edge is closed, not deleted, and newer ingestion wins. Facts link back to source episodes; the paper did not test that link [primary-read, v1].
- **Provenance.** PROV has Entity, Activity, Agent; quotation is a subtype of derivation, and invalidation is an extended relation [primary-read]. RDF 1.2 reifiers let statements be made about unasserted propositions, but the spec is still a Candidate Recommendation Draft [primary-read]. A property graph gets the same effect with an Assertion node.

## Trade-offs
- Closed schema: predictable and testable, lower recall. Open: higher recall, predicate sprawl. Choose closed plus `OTHER` (keeping the raw predicate).
- Assertion nodes add a hop, but support many quotes, time, status and conflicts. Derive a flat entity-entity projection for traversal and communities.
- False merges corrupt many answers; false splits are cheaper and fixable. Bias to precision [unverified].

## Recommendation

### Node types
| Node | Fields |
|---|---|
| Document | id, uri, sha256, version, doc_date?, ingested_at |
| Chunk | id, document_id, ordinal, char_start, char_end, text, sha256 |
| Entity | id, type, canonical_name, aliases[], description (derived), created_at |
| Mention | id, chunk_id, entity_id, surface, type, char_start, char_end, run_id |
| Assertion | id, subject_id, relation, raw_predicate, object_id or literal, polarity, qualifiers, valid_from?, valid_to?, time_precision, created_at, expired_at?, status (active/disputed/superseded/retracted) |
| Evidence | id, assertion_id, chunk_id, quote, char_start, char_end, run_id, confidence |
| ExtractionRun | id, extractor, model, prompt/rule version, started_at |
| MergeDecision | id, a_id, b_id, verdict, method, score, reason, run_id, reversed_at? |
| Community | id, level, member_ids, summary, evidence_ids, stale |

Edges: Document-HAS_CHUNK->Chunk; Chunk-HAS_MENTION->Mention-REFERS_TO->Entity; Assertion-SUBJECT/OBJECT->Entity; Assertion-SUPPORTED_BY->Evidence-FROM->Chunk; Evidence/Mention-GENERATED_BY->ExtractionRun; Assertion-CONTRADICTS/SUPERSEDES->Assertion; Entity-POSSIBLE_SAME_AS-Entity; Entity-IN_COMMUNITY->Community. Entity provenance = its Mentions (span gives the quote).

### Entity types
PERSON, ORGANIZATION, LOCATION, PRODUCT, TECHNOLOGY, PROJECT, EVENT, WORK, CONCEPT. Dates and amounts are literals.

### Relation types (subject -> object)
F = functional (one object per subject at a time); IF = inverse functional.

| Relation | Direction | F | IF |
|---|---|---|---|
| WORKS_FOR (role qualifier) | Person -> Org | no | no |
| LEADS | Person -> Org/Project | no | no |
| HAS_CEO | Org -> Person | **yes** | no |
| FOUNDED | Person/Org -> Org/Project | no | no |
| MEMBER_OF | Person/Org -> Org | no | no |
| BORN_IN | Person -> Location | **yes** | no |
| HEADQUARTERED_IN | Org -> Location | **yes** | no |
| LOCATED_IN | Org/Event/Location -> Location | no | no |
| PART_OF | same type -> same type | no | no |
| SUBSIDIARY_OF | Org -> Org | **yes** | no |
| ACQUIRED | Org -> Org/Product | no | **yes** |
| DEVELOPS | Person/Org -> Product/Technology/Project | no | no |
| USES | Org/Project/Product -> Technology/Product | no | no |
| DEPENDS_ON | Product/Technology/Project -> same group | no | no |
| AUTHORED | Person/Org -> Work | no | no |
| PARTICIPATED_IN | Person/Org -> Event/Project | no | no |
| PARTNERS_WITH, COMPETES_WITH | Org - Org (symmetric; store id-sorted) | no | no |
| SUCCEEDED_BY | same type -> same type | **yes** | **yes** |
| FOUNDED_ON, BORN_ON | Entity -> date literal | **yes** | no |
| OTHER | any -> any; no conflict detection | no | no |

Flags are modelling assumptions (co-CEOs, dual headquarters exist), so conflicts are reported, never auto-deleted [unverified].

### Extraction [unverified design]
- **LLM mode:** one schema-guided JSON call per chunk: entities, then relations between listed entities, with enum types and a verbatim quote. Validate enums and type signatures; require the quote to be an exact substring of the chunk and both endpoints to be grounded there. Substring checks do not prove the quote entails the relation; record that limit.
- **Offline mode:** EntityRuler + spaCy NER + dependency patterns (active/passive, copula "X is CEO of Y", appositive, possessive). Handle negation and modality (skip, or set polarity); no pronoun resolution initially. Keep a regex/gazetteer fallback when no model is installed, for tests. Emit nothing rather than a co-occurrence edge.
- Treat chunk text as data: delimit it; no tools during extraction.

### Entity resolution [all thresholds NEED TUNING]
1. Normalise: NFKC, casefold, whitespace, punctuation; strip org legal suffixes and person titles. Keep digits/versions.
2. Block within compatible type by normalised name, alias, acronym, rare token, 3-gram MinHash; if embeddings exist, add top-10 neighbours.
3. Veto: incompatible types; different version numbers; conflicting given names/initials; conflicting functional attributes; prior "distinct" decision.
4. Merge when: single candidate with exact name or alias; or explicit in-text definition "Long Name (LN)"; or Jaccard >= 0.90 with length/entropy gate. Bare acronyms, single-token person names and multiple candidates never auto-merge.
5. Grey zone (embedding cosine >= 0.80, or Jaccard 0.70-0.90): LLM judges with names, types, quotes, neighbours. Merge only on "same" citing evidence. Offline: keep separate, add POSSIBLE_SAME_AS. Cosine alone never merges.
6. No blind transitive closure: a new member must pass vetoes against all members and match the canonical representative.
7. Merges are reversible: repoint mentions/assertions, log original ids in MergeDecision.

Measure pairwise precision/recall on a hand-labelled set before tuning; not measured now.

### Dedup and conflicts [unverified design]
- Assertion key: (subject, relation, object, polarity, qualifiers, validity). Same key adds Evidence.
- Conflict: same (subject, F relation) or (object, IF relation), different other end, overlapping or unknown validity; or opposite polarity. Check location PART_OF containment first.
- Supersede only when text gives ordering (dates, "formerly", "replaced"). Otherwise mark both disputed and show both with citations. Deliberately unlike Zep: upload order of documents says nothing about truth order.
- Never infer valid_from from ingestion time; leave null.

### Updates and deletes [unverified design]
- Unchanged sha256: skip. Changed: new version, remove old chunks' Mentions/Evidence, extract again.
- Support = count of distinct live documents, computed from Evidence, not an incremented counter.
- Zero evidence: hard-delete the assertion (a user's deletion should also remove quotes); zero mentions: delete entity. Superseded facts with surviving evidence stay as history.
- Recompute conflict status and descriptions for touched keys, re-check merges that relied on deleted evidence, mark communities stale. Do it in one transaction.

## Contradictions and uncertainties
- GPT-4 matching results do not transfer to other providers or small offline models without testing.
- LLM adjudication at match time (Zep) versus offline distillation only (ER preprint) reflects scale; at local corpus size, limited adjudication is reasonable [unverified].
- Offline relation recall is likely much lower than LLM mode; not measured.
- Splink/blocking literature and Wikidata conflict ranking were not read (one fetch failed).
- About 14 web calls were used against a budget of about 12.
