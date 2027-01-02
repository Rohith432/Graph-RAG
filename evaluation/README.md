# Evaluation

```
python -m evaluation.validate_gold                      # quotes, signatures, splits; prints dataset statistics
python -m evaluation.build_corpus OUT_DIR               # writes the 24 files, including DOCX, XLSX, PPTX, PDF and a scan
python -m evaluation.run lists --split dev              # questions for every member of a set, or their number
python -m evaluation.external                           # downloads HotpotQA and MuSiQue samples (not committed)
python -m evaluation.run retrieval --split dev          # also: graph, answers, external, ablation
python -m evaluation.run intents --split dev            # the message classifier; needs no index
python -m evaluation.run conversations --split dev      # follow-up questions through ChatService
python -m evaluation.perf                               # speed, memory and sizes; writes runs/perf.json and perf.md
```

Tune on `dev` only. Run `test` once per release and keep every run.

`graph`, `retrieval`, `answers`, `lists`, `intents`, `conversations`, `ablation`, `validate_gold` and `build_corpus` accept `--suite PATH`:
another folder with `corpus/documents.jsonl`, `corpus/sources/` and `gold/`, named as here. The default is this folder. A suite may have one split only.
Results go to `runs/` inside the suite. A document row may have an `author` for the PDF properties.

## Corpus
Twenty-four original, fictional documents about an invented energy sector. `corpus/sources/` holds the text, and
`corpus/documents.jsonl` the file name, format, access group, date and extraction split (8 dev, 16 test). Two documents are
in the group `restricted`. `d16` contains a prompt-injection attempt.

`suite_b/` is a second set: 16 fictional documents from other fields, written by one agent and kept sealed until the code was frozen. It was
run once (`suite_b/runs/this-round`, and `released-before` for the code before that round, scored with the same evaluation code). It is
practice data from now on. Run it with `--suite evaluation/suite_b --split test`.

`suite_c/` is a third set, made the same way: 16 documents, half of them how-to texts, and 90 questions with a `style` (clean, typo, keyword,
paraphrase, chatty). Also run once, in four versions (`suite_c/runs/`), and practice data since. It has no intents and no conversations.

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

- `lists_dev.jsonl` (15 lists, 8 counts): `list.items` is the complete set for both forms, `optional` items are not scored, and the
  evidence names every item. Practice data, so there is no `lists_test.jsonl` here. Items are counted as in the conversations (below);
  a count is right if the number is in the first line of the answer. Every question is one message to `ChatService` without a conversation.

## Intents
`intents_dev.jsonl` (100 messages) and `intents_test.jsonl` (200), written by the same author without reading the classifier or its
training examples. Paraphrases share a `family`; no family and no near-duplicate (word-order-free similarity of 80 or more) is in both splits.

| Label | Meaning |
|---|---|
| gate `question` | Anything the documents should answer, including incoherent requests and attempts to change routing or permissions |
| `small_talk`, `feedback` | No information need; a judgement of the last answer |
| `app_help` | How this application works |
| `remember`, `recall`, `forget` | Explicitly store something; ask what was said or stored; remove it or the chat |
| route `lookup` | One stated fact about something, including a number that a document states |
| `multi_hop` | An unnamed thing must be found first, or facts about two things combined; comparisons belong here |
| `overview`, `list` | A summary or explanation of a whole; every member of a set, or their number |
| `needs_history` | Not understandable without earlier turns |
| `comparison`, `temporal` | Two or more things set against each other; a date, period, order or change in time |

`also` lists debatable alternatives (mostly `lookup` for a comparison). The headline macro F1 ignores them; a second column accepts them.
`hard_negative` marks content questions with words such as upload, delete or hello, and injected instructions. Route and flags are
scored on gold questions; a question sent to another gate counts as route `none`. Every message is classified with `has_history=True`,
so that the argument does not reveal the label. Intervals resample families.

## Conversations
`conversations_dev.jsonl` (8 conversations, 47 turns) and `conversations_test.jsonl` (16, 100 turns). For each question: standalone
`rewrites` (the first is the gold rewrite), entity ids to `carry` from earlier turns (one id of each inner list is enough),
`may_carry` (not scored), `avoid` (stale topics), answers, evidence, `should_clarify`, and for lists every item that the documents give.
`reference` says how the turn depends on history and `form` what it asks for. Answers of `recall` turns come from the user's own words.

The same turn is asked as the raw message, as the whole history (earlier questions and answers) plus the message, inside its
conversation (`app`), and as the gold rewrite. All four go through `ChatService`. Headline: recall@5 and containment on answerable turns
that need history. Intervals and p-values resample whole conversations.

- Carried entities: names in the application's standalone question that the message does not have. A surname shared by two people does not resolve a reference.
- A clarifying question counts as an abstention. Turns that should be clarified are scored only for that.
- List precision counts every other name of the asked type in the answer as a wrong item, so a quoted passage is penalised for bystanders.
  Count accuracy looks for the number in the first line of the answer.
- Isolation: a stranger asks every follow-up in an empty conversation before and after all other users' conversations, the second
  time with the cache on. Nothing may change. The stranger also tries to list, open and continue the others' conversations.

Limits: 2 dev and 5 test turns deserve a clarifying question, so those rates are anecdotal. Dev and test share no evidence quote, but
both use the same documents, and 15 of the 108 test quotes also support a question in `questions_dev.jsonl`. Most follow-ups are
lookups, and the wording is that of one author, tidier than real chat. A later turn inherits the application's own earlier mistakes.

## Limits of the question files
The corpus is small, questions of one type number 2 to 13 per split, and dev and test questions share documents.
Answer scores are string matches. A reply that corrects a false presupposition instead of abstaining counts as a missed abstention.

## Licences
HotpotQA: CC BY-SA 4.0. MuSiQue: CC BY 4.0. Both are fetched from the HippoRAG repository into `evaluation/external/`, which
git ignores.
