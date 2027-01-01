# Evaluation

```
python -m evaluation.validate_gold                      # quotes, signatures, splits; prints dataset statistics
python -m evaluation.build_corpus OUT_DIR               # writes the 24 files, including DOCX, XLSX, PPTX, PDF and a scan
python -m evaluation.external                           # downloads HotpotQA and MuSiQue samples (not committed)
python -m evaluation.run retrieval --split dev          # also: graph, answers, external, ablation
python -m evaluation.perf                               # speed, memory and sizes; writes runs/perf.json and perf.md
```

Tune on `dev` only. Run `test` once per release and keep every run.

## Corpus
Twenty-four original, fictional documents about an invented energy sector. `corpus/sources/` holds the text, and
`corpus/documents.jsonl` the file name, format, access group, date and extraction split (8 dev, 16 test). Two documents are
in the group `restricted`. `d16` contains a prompt-injection attempt.

## Gold labels
Written by one language-model author from the sources, not from the extracted graph, then reviewed a second time. No human
has checked them and there is no agreement figure.

- `entities.jsonl`: one row per entity and document, with the names used there. `optional` entities are not required and not penalised.
- `clusters.jsonl`: the same entities across documents.
- `relations.jsonl`: relations with the sentence that states them. `modality` is `asserted`, `planned`, `rumour` or `injected`;
  `polarity` is `negative` for denials. Only asserted, positive, non-optional rows are required. The rest are traps or debatable readings.
  `endpoints_in_quote` is false when a pronoun or a table title stands for one end. `OTHER` is not labelled.
- `questions_dev.jsonl` (40), `questions_test.jsonl` (60): evidence rows with the same `fact` number are alternatives, and any one
  of them is enough. No evidence quote is shared between the splits. `groups` is what the reader may see.

Limits: the corpus is small, questions of one type number 2 to 13 per split, and dev and test questions share documents.
Answer scores are string matches. A reply that corrects a false presupposition instead of abstaining counts as a missed abstention.

## Licences
HotpotQA: CC BY-SA 4.0. MuSiQue: CC BY 4.0. Both are fetched from the HippoRAG repository into `evaluation/external/`, which
git ignores.
