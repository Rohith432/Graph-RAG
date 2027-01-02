# Offline query repair, normalisation and expansion (no LLM, CPU)

**[LT]** = local test run for these notes on 2027-01-02 (scripts `/tmp/oqr/exp.py`, `/tmp/oqr/exp2.py`; temporary). 300 MuSiQue questions over 4,657 passages and 300 HotpotQA questions over 2,974 passages; Porter-stemmed BM25, the project's int8 MiniLM, RRF. "Typo" = one random edit in one content word of 4+ letters. Synthetic typos, one seed, multi-hop questions: indicative only.

## 1. Typo correction against the collection's vocabulary

### Takeaway
Correct only words absent from the collection, allow 1 edit for short words and 2 for longer ones, and choose between equally close candidates by context. Frequency alone gets both of the user's own typos wrong.

### Cited Findings
- Elasticsearch `AUTO`: 0–2 characters exact, 3–5 one edit, over 5 two edits — [Elastic docs](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/common-options)
- SymSpell: MIT; 0.033 ms/word at distance 2; ranks by distance, then frequency; expects lowercase — [SymSpell](https://github.com/wolfgarbe/SymSpell)
- `LookupCompound` repairs wrongly inserted and wrongly omitted spaces, 0.2 ms/word. Bundled lists: about 80,000 English words, plus bigrams — [SymSpell](https://github.com/wolfgarbe/SymSpell)
- Python port `symspellpy` 6.10.2, released 2026-11-07, MIT, Python ≥3.10 — [PyPI](https://pypi.org/project/symspellpy/)
- RapidFuzz 4.0.1 is already a project dependency. A brute-force OSA (edit distance counting a swap as one edit) scan over 26,000–33,000 words took 1.3–1.6 ms per word [LT]
- Top-1 repair, nearest then most frequent: 83% and 85% correct. With context choosing among ties: 86% and 91%. [LT]
- **The user's example:** in MuSiQue, "suger" is 1 edit from *super* (31 passages) and *sugar* (8); "harvet" is 1 edit from *harvey* (7) and *harvest* (2). Frequency picks the wrong word both times [LT]
- On unmodified questions the rule changed 6 of 300 and 13 of 300. Good: aquire→acquire. Bad: Axum→alum, anytime→anime, busier→buster. Retrieval barely moved [LT]
- spaCy `en_core_web_md` is no spelling dictionary: 17–19% of the typos have a vector, including "suger". It also tags "suger" and "Harvet" as PROPN at times. Neither `is_oov` nor PROPN can gate correction [LT]

### Inferences
Recommended algorithm:
1. **Vocabulary:** unstemmed lowercase word → passage count, plus adjacent-pair counts, built at ingestion from readable text only. Do not use Porter stems as targets. With access groups, build per group, or a correction can reveal a hidden word.
2. **Skip a token if** it is under 4 characters; contains a digit; is a stopword; its surface form *or stem* is in the collection; is quoted or all-caps; or matches an entity name or alias.
3. **Candidates:** OSA distance ≤1 for 4–5 letters, ≤2 for 6+; keep only the smallest distance.
4. **Choose** by (a) an adjacent pair with the neighbouring query word ("sugar cane"); (b) a passage also holding the other query words, IDF-weighted; (c) same first letter; (d) log frequency. Tested weights: 3, IDF sum, 0.5, 0.3 × log.
5. **Act by confidence:** one clear candidate → replace; near tie → OR the top 2–3 in BM25 and use the best for MiniLM; capitalised mid-sentence or distance 2 → keep the original as well. Always show "Searched for … instead of …".
6. **Valid word absent from the collection** ("anytime", "busier"): check a real word list first and, if found, leave it. Its absence is evidence that the collection may lack the answer.
7. **Compounds:** for adjacent words a, b, if `ab` is in the vocabulary, OR it in; for an unknown word, try every split where both parts are known and the pair occurs. Keep *both* forms: `("sugar cane" OR sugarcane)`. Repair spelling before joining.
8. **Skip** phonetic matching (or only suggest, for names) and trigram FTS5: the latter works in the project's SQLite 3.55.0, but RapidFuzz is simpler. `spellfix1` is not compiled in [LT].

### Gaps
- Not measured: step 7 and the word-list check. Not sourced: Norvig, phonetics, spellfix1 (step 8 is judgement). No real user typos available.

## 2. Synonym and word-form expansion

### Takeaway
Stemming (already in the FTS5 index) plus a small, low-weight synonym list is safest. Blind feedback (RM3) raises recall but often lowers the first result, which matters most for question answering.

### Cited Findings
**WordNet**
- Open English WordNet 2026 (released 2026-12-11): CC BY 4.0 (attribution needed); 136,018 words, 107,535 synsets; a fork of Princeton WordNet — [repo](https://github.com/globalwordnet/english-wordnet)
- TREC-2, synsets picked *by hand*, added terms weighted 0.5: MAP 0.3408 → 0.3397, i.e. no gain. — [Voorhees](https://trec.nist.gov/pubs/trec2/papers/txt/21.txt)

**Pseudo-relevance feedback (PRF), BM25 → BM25+RM3**

| Set | MAP | RR | nDCG@10 | R@1000 |
|---|---|---|---|---|
| DL 2019 | .377→.427 | .825→.817 | .506→.518 | .739→.788 |
| DL-HARD | .185→.193 | .542→.438 | .285→.256 | .629→.652 |

- Source for the table (DL 2020 behaves alike); the authors blame query drift — [Li et al.](https://arxiv.org/pdf/2108.11044)
- Small collections, RM3 (10 passages, 10 terms): MRR@10 .723→.551 and .882→.758 at 50% original weight; .646 and .829 at 80% [LT; untuned]

**Embedding neighbours**
- word2vec neighbours beat the plain baseline (Robust MAP .265→.284 to .296), but RM3 (.330) was significantly better on every set — [Roy et al.](https://arxiv.org/pdf/1606.07608)
- MiniLM neighbours from the collection (top 2, cosine ≥0.6): full weight hurt (.723→.666; .882→.847); weight 0.3 was neutral (.725; .883) [LT]
- Isolated-word cosines miss real synonyms: harvest–harvesting .92, but **harvest–reap .26, harvest–cut .36**, sugarcane–cane .60 [LT]

### Inferences
- Neither embeddings nor "first WordNet sense" can be trusted for harvest/cut/reap. Use a curated table of question-relevant verbs, or WordNet filtered: same part of speech, first 1–2 senses, synonyms only (no hypernyms), **and the synonym occurs in the collection near another query word**.
- FTS5 `bm25()` has no per-term weights. Run the expansion as a separate query and fuse it below the original in RRF (weight about 0.3).
- Never expand names, numbers, dates, negations or antonym-prone words (north/south). Keep RM3 off by default.

### Gaps
- WordNet expansion was not measured on passage QA, nor its download size found. Bo1 and keyword extraction (YAKE, RAKE) were not researched.

## 3. Wrappers, telegraphic questions, answer type

### Takeaway
Stripping the leading wrapper is the best-evidenced rewrite here. Telegraphic questions already search well.

### Cited Findings
- Removing leading "stop structure" by hand raised nDCG@5 from .176 to .360 (Yahoo) and .194 to .359 (Bing) on difficult long queries, against .226 and .253 for stopword removal alone — [Huston & Croft](https://ciir-publications.cs.umass.edu/pub/web/getpdf.php?id=899)
- An automatic tagger came close to manual removal (precision .915–.938). Typical error: dropping "define turf" from "define turf toe as in football" — [same](https://ciir-publications.cs.umass.edu/pub/web/getpdf.php?id=899)
- MiniLM cosine to a passage answering the harvest question [LT]:

| Query | Cosine |
|---|---|
| when to harvest sugarcane | .84 |
| When should sugarcane be harvested? | .79 |
| when to harvest sugar cane | .75 |
| best time to cut cane | .37 |
| when to Harvet suger cane | **.35** |

### Inferences
- **Order:** normalise → strip wrapper → repair → join compounds → parse → answer type → expand.
- **Wrapper rule:** anchored at the start, looped, e.g. `^(hi|hello|please|can you|could you|tell me|i want to know|do you know|i was wondering)\b[\s,]*`. Stop if fewer than two content words would remain. Never strip "define", "compare", "list" or "how many" without first recording them as intent.
- **Answer type**, first match wins, run on the repaired text:

| Pattern | Type | Passage cues |
|---|---|---|
| when / what year / `(best\|right) (time\|season) (to\|for)` | TIME | dates, months, "after N months", "when …" |
| how many / how much | NUMBER | digits, units |
| how long / how often | DURATION | number + time unit |
| who; where | PERSON/ORG; PLACE | NER |
| how to / how do / steps | PROCEDURE | imperatives, lists |
| why / reason / cause | REASON | because, due to |
| what is / define / bare noun | DEFINITION or OVERVIEW | "X is a" |
| is / does / can + subject | YES_NO | – |

- **"When to VERB" is not "when did X VERB":** the first asks for a season, maturity sign or condition, so use the type as a re-ranking bonus, never a date-only filter.
- **Rebuild by template:** "when to V O" and "best time to V O" → "When should O be V-ed?"; "how to V O" → "How do you V O?"; bare noun → "What is O?" plus an overview intent. Display only, or an *extra* query: the original scored higher.

### Gaps
- No accuracy figure found for rule-based answer types; measure on the project's intent set.

## 4. Dense retrieval under typos

### Takeaway
Dense retrievers are not typo-proof. One misspelt word hurts BM25 and dense search, most of all in short queries; repair recovers nearly all of it.

### Cited Findings
- BERT dual encoder, MS MARCO MRR@10: 28.1 clean, 15.1 with random typos, 11.8 when typos hit non-stopwords, 10.5 on entity mentions — [Sidiropoulos & Kanoulas](https://arxiv.org/pdf/2205.02303)
- MS MARCO MRR@10, clean→misspelled: BM25 18.7→9.5, ANCE 33.0→20.3. Real typos (DL-Typo, only 60 queries), nDCG@10: BM25 52.7→21.2, ANCE 60.6→34.0 — [ToRoDer paper](https://arxiv.org/html/2304.08138v2)
- Spell-checking before CharacterBERT: 30.4 on misspelled against 32.6 clean; on DL-Typo 71.4 against 71.5. The checker was Bing's; an offline one may do worse — [same](https://arxiv.org/html/2304.08138v2)
- Repair by the section 1 rule, MRR@10, MuSiQue / HotpotQA [LT]:

| Query | BM25 | MiniLM |
|---|---|---|
| Full, clean | .723 / .882 | .758 / .872 |
| Full, typo | .667 / .855 | .705 / .858 |
| 2-word, clean | .529 / .744 | .475 / .681 |
| 2-word, typo | .471 / .659 | .377 / .485 |
| 2-word, context repair | .529 / .743 | .476 / .671 |

- Full queries, RRF of both legs: clean .774 / .899, typo .717 / .878, frequency repair .766 / .897 [LT]

### Inferences
- Repair once, before both legs; hybrid search is no substitute.
- Two-word queries lost up to 29% of MiniLM's MRR, so short questions gain most.
- Gate each step on a typo set *and* an unchanged clean set.

### Gaps
- No published MiniLM typo result found.
- LT edits rarely touch a word's first letter, which favours the same-first-letter rule.
