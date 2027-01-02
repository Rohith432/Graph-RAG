# Repair first, rewrite rarely, decline honestly

Repair the question's spelling against the words in the user's own documents, search with that repaired question, and treat everything else as optional. Repair works without an API key and has the clearest benefit: one typo damages both keyword and embedding search, especially for short questions, and correction recovers most of the loss. Rephrasing and expansion have mixed evidence, so run them as extra, low-weight searches that never replace the user's question. With a key, one structured model call can add standalone follow-ups, a few alternatives and, for multi-part questions only, sub-questions. To choose an answer, score sentences with a small local ranking model, then answer, show "this may help", or decline. The main remaining risk is a passage that is *about* the topic but does not *answer* the question; nothing we tested separates the two reliably.

**How to read this report.** Linked statements are sourced facts. **[Local]** marks our own tests of 2 January 2027, unpublished and indicative only. **[Inference]** marks our judgement. Nothing covers the whole design.

## One typo does more damage than awkward phrasing

On MS MARCO, a standard ranking score (MRR@10, where higher is better) fell **from 18.7 to 9.5 for keyword search** and from 33.0 to 20.3 for an embedding retriever when queries were misspelled ([ToRoDer](https://arxiv.org/html/2304.08138v2)). Spell-checking with Bing brought another retriever back to 30.4, against 32.6 on clean queries.

**[Local]** With synthetic typos in two-word queries, the app's MiniLM embedding model dropped from .475 to .377 on MuSiQue and from .681 to .485 on HotpotQA; context-aware repair restored .476 and .671. Full-length questions lost much less. The example, scored by similarity to a passage that answers it:

| Query [Local] | Similarity |
|---|---|
| when to Harvet suger cane | **.35** |
| when to harvest sugar cane | **.75** |
| when to harvest sugarcane | .84 |
| When should sugarcane be harvested? | .79 |
| best time to cut cane | .37 |

The short form (.84) beat the polished sentence, so grammar is not the problem. "Cut cane" scored poorly, so synonyms need help.

## Without a key, six small steps are enough

| Step [Inference] | What to do | "when to Harvet suger cane" |
|---|---|---|
| 1. Tidy | Normalise spacing; strip openers such as "can you tell me" | No change |
| 2. Repair | Correct only words missing from the documents | harvest, sugar |
| 3. Join | Search both spaced and joined forms | "sugar cane" OR sugarcane |
| 4. Identify | Use word rules for the type of answer wanted | Timing: a season, age or sign of maturity |
| 5. Expand | Add a few checked synonyms as a separate, weaker search | cut, reap, if used near "cane" in the documents |
| 6. Split | Only on clear multi-part wording | None |

**Repair needs context, not word frequency.** **[Local]** In the MuSiQue text, "suger" is one edit from both *super* (31 passages) and *sugar* (8), while "harvet" is one edit from *harvey* (7) and *harvest* (2). Choosing the commoner word gets **both wrong**. Using neighbouring words to break ties raised correct repairs from 83% to 86% on MuSiQue and from 85% to 91% on HotpotQA.

**[Inference]** Allow one edit for 4–5 letter words and two for longer ones, close to [Elasticsearch's default](https://www.elastic.co/docs/reference/elasticsearch/rest-apis/common-options). Prefer a candidate that forms a known pair with its neighbour ("sugar cane"). Skip numbers, codes, quoted text and known names. If two candidates are close, search both. Always show the correction, with an undo. Where documents have access groups, build a vocabulary per group, or a correction could reveal a hidden word.

Repair can also cause harm. **[Local]** It altered 6 and 13 of 300 questions in the two untouched sets, including "anytime" to "anime". Checking an English word list first should prevent many such errors, but is untested.

**Strip wrappers.** Removing wordy openings from difficult long queries raised nDCG@5, another ranking score, from .176 to .360 on Yahoo ([Huston & Croft](https://ciir-publications.cs.umass.edu/pub/web/getpdf.php?id=899)).

**Keep expansion on a short leash.** Automatic expansion from top results (RM3) found more relevant documents on a hard benchmark but cut the rank score of the first relevant hit from .542 to .438 ([Li et al.](https://arxiv.org/pdf/2108.11044)). **[Local]** Embedding neighbours miss the needed words: harvest–reap scored just .26. **[Inference]** Use a small curated verb list, and leave RM3 off.

**[Inference]** Answer type should nudge ranking, not filter it. "When to harvest" may be answered by "when the lower leaves yellow", which contains no date.

## With a key, add one guarded call

The evidence does not support rewriting every question. A prompt-only rewrite changed retrieval by **-9.0% on one dataset, +5.1% on another and nothing significant on a third** ([2026 study](https://arxiv.org/html/2603.13301v1)). Across 11 expansion methods and 24 retrieval models, stronger retrievers gained less ([Weller et al.](https://arxiv.org/abs/2309.08541)). Microsoft reports only +0.6 points on average from adding rewriting to hybrid search with reranking ([vendor claim](https://techcommunity.microsoft.com/blog/azure-ai-services-blog/-/4302729)).

Two cases are stronger. For follow-ups, a standalone rewrite raised keyword Recall@5 from 0.20 to 0.25 ([MTRAG](https://arxiv.org/html/2501.03468v1)). For questions needing several documents, splitting plus reranking raised MRR@10 from 0.464 to 0.635, although reranking alone reached 0.574 ([Ammann et al.](https://arxiv.org/html/2507.00355v1)). That model produced the maximum five sub-questions for 98.6% of HotpotQA queries, though 67.4% needed only two facts, so ask for the fewest needed.

**[Inference]** Request one structured reply containing the corrected question, intent, standalone question, up to three alternatives, sub-questions (none by default) and whether clarification is needed. Then apply four guards:

| Guard | Rule |
|---|---|
| Never wait on the model | Start the local search at once; on timeout or invalid output, use it alone |
| Check in code | Reject variants that lose or add a number, date, unit, code, quote or negation |
| Keep the original dominant | Weight 1.0 for the repaired original, about 0.3–0.5 for alternatives |
| Ask rarely | One question, only if the readings lead to materially different answers |

In the example, the model must not invent a region; if timings differ by region, show them or ask. Keep cloud use opt-in, because the question leaves the machine.

## Rank against the user's question, then choose one of three outcomes

In one enterprise test, ranking results against a rewrite cut top-1 accuracy to as low as **7.83%**, against 29.57% when anchored to the original ([2026 study](https://arxiv.org/html/2603.02153v1)). **[Inference]** Rank against the original with only validated spelling fixes. For follow-ups, add the resolved reference. Use sub-questions as a coverage checklist.

A 23 MB ranking model (MiniLM-L6, compressed) picks the right sentence more often than counting shared words. **[Local]** We used 1,500 [SQuAD 2.0](https://raw.githubusercontent.com/rajpurkar/SQuAD-explorer/master/dataset/dev-v2.0.json) questions on two CPU cores, supplying the paragraph. Cut-offs were fitted on the same sample, so results are optimistic.

| [Local] | Shared words | MiniLM-L6 |
|---|---|---|
| Right sentence ranked first | 82.5% | **87.6%** |
| Answerable questions answered, allowing 1% false answers on wrong paragraphs | 52.5% | **84.2%** |
| Same, allowing 5% false answers on near-miss questions | 0% | **17.9%** |
| Typical time per question | <0.1 ms | 16.6 ms |

The third row is the warning: keeping near-miss errors low means declining most answerable questions. One typo also cut the 84.2% to 60.6%.

**[Inference]** Use two cut-offs, set on the app's own questions:

| Evidence | Response |
|---|---|
| Strong, and the checks pass | Quote the sentence with its citation |
| Middling, or a check fails | "I couldn't find a direct answer; this passage may help" |
| Weak | Decline, show what was searched, and suggest a rewording |

The checks cover what the score misses: matching names, numbers, years and negation, plus the expected kind of answer. A passage on *planting* sugar cane, or harvesting *maize*, must not pass as an answer. With a key, the model may compose the answer from retrieved passages, but must be allowed to say "not found".

Small question-answering readers are no shortcut: one scores 73.9 on unanswerable questions, implying about 26% answered wrongly by default ([model card](https://huggingface.co/deepset/minilm-uncased-squad2)). Pairing one with the ranking model is worth testing.

## What remains uncertain

The local typo tests used single random edits, one seed and multi-hop questions, not real users' typing. Joining compounds, curated synonyms, answer-type rules and the fusion weights are unmeasured. Many paper figures were read through a summarising tool; check them before quoting.

The ranking model is available in a [third-party npm package](https://registry.npmjs.org/kontexta-reranker-model/latest). Before shipping, compare its checksum with the official release; before commercial use, check the training data's terms.

## Conclusion

Build in this order: contextual repair with a visible correction, the sentence ranker with three outcomes, then the optional model call.

Before tuning, write test questions in four groups: clean, misspelled, multi-part and near-miss unanswerable. Keep a step only if it helps its target group without hurting the clean one, and report wrong answers separately from declined ones.
