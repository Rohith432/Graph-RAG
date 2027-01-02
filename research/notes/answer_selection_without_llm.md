# Picking the answer sentence, and deciding whether to answer, without an LLM (CPU)

"Local test" = run by this researcher on 2027-01-02, not published. Setup: 2-core Intel Xeon (AVX-512 VNNI, AMX), 7 GB RAM, onnxruntime 1.32, 1,500 random questions from [SQuAD 2.0 dev](https://raw.githubusercontent.com/rajpurkar/SQuAD-explorer/master/dataset/dev-v2.0.json) (749 answerable, 751 not), seed 0. The correct paragraph is given, split into about 5.3 sentences; each sentence is scored against the question. Cut-offs were set on the same sample, so they are optimistic. SQuAD is Wikipedia text with heavy word overlap.

## 1. Small extractive QA readers with unanswerable support

### Takeaway
Small SQuAD 2.0 readers reach about 80-82 F1 and wrongly answer 19-26% of unanswerable questions at default settings. None was found in PyPI or npm.

### Cited Findings
| Model | SQuAD 2.0 F1 | HasAns F1 / NoAns | Parameters | Weights licence |
|---|---|---|---|---|
| [deepset/minilm-uncased-squad2](https://huggingface.co/deepset/minilm-uncased-squad2) | 79.5 | 85.1 / 73.9 | 33.4M | CC-BY-4.0 |
| [deepset/tinyroberta-squad2](https://huggingface.co/deepset/tinyroberta-squad2) | 81.9 | 82.7 / 81.2 | 81.5M | CC-BY-4.0 |
| [deepset/deberta-v3-base-squad2](https://huggingface.co/deepset/deberta-v3-base-squad2) | 87.4 | not listed | ~0.2B | CC-BY-4.0 |
| [VMware/tinyroberta-mrqa](https://huggingface.co/VMware/tinyroberta-mrqa) | n/a (MRQA) | n/a | 81.5M | Apache-2.0 |

- Harder questions hurt: on adversarial_qa, TinyRoBERTa gets 37.0 F1 and DeBERTa-v3-base 44.1 (self-reported) — [TinyRoBERTa](https://huggingface.co/deepset/tinyroberta-squad2), [DeBERTa](https://huggingface.co/deepset/deberta-v3-base-squad2)
- Domain shift: TinyRoBERTa-MRQA drops from 80.1 F1 (eval) to 64.2 (test); RoBERTa-base 80.1 to 66.5; MiniLMv2-L6 77.2 to 63.3 — [VMware card](https://huggingface.co/VMware/tinyroberta-mrqa)
- ONNX exists for TinyRoBERTa: `tomasmcm/deepset-tinyroberta-squad2-onnx`, `onnx/model_int8.onnx` 82.1 MB, full precision 326 MB, CC-BY-4.0 — [file list](https://huggingface.co/tomasmcm/deepset-tinyroberta-squad2-onnx/tree/main/onnx)

### Inferences
- False-answer rate at default settings = 100 minus NoAns: about 26% for MiniLM and 19% for TinyRoBERTa. A stricter cut-off is needed for "wrong answers rare".
- MiniLM in int8 should be about 34 MB (one byte per parameter).
- CC-BY-4.0 allows commercial use with attribution. VMware's MRQA model is Apache-2.0, but the card says nothing about the "no answer" case, so treat it as unable to abstain by itself.

### Gaps
- Not checked: DistilBERT, ELECTRA-small and DeBERTa-v3-small readers; licence terms of the SQuAD and MRQA data.
- No reader was run locally (weights unreachable), so reader CPU latency is unmeasured.

## 2. Cross-encoders, QNLI and abstaining

### Takeaway
A 23 MB MiniLM cross-encoder picks the right sentence slightly better than word overlap and is much better at rejecting off-topic text without demanding shared words. It cannot tell "on topic" from "actually answers the question"; nothing small found here does that reliably.

### Cited Findings
**Local test, scoring every sentence of one paragraph**

| Scorer | Size | Right sentence on top | AUC vs another paragraph of same article | AUC vs SQuAD "impossible" | ms per question, p50 / p95 |
|---|---|---|---|---|---|
| Word overlap (share of question words) | 0 | 82.5% | 0.959 | 0.573 | <0.1 / 0.1 |
| ms-marco TinyBERT-L2 int8 | 4.5 MB | 83.8% | 0.968 | 0.628 | 2.0 / 4.1 |
| ms-marco MiniLM-L6 int8 | 23.0 MB | 87.6% | 0.986 | 0.674 | 16.6 / 42.1 |
| ms-marco MiniLM-L6 fp32 | 91 MB | 87.9% | 0.983 | 0.674 | 52.2 / 138.6 |

**Local test, share of answerable questions answered at a fixed false-answer rate**

| Scorer | 1% false, wrong paragraph | 5% false, wrong paragraph | 5% false, SQuAD "impossible" |
|---|---|---|---|
| Word overlap | 52.5% (93.9% right sentence) | 79.4% (89.2%) | 0% |
| MiniLM-L6 int8 | 84.2% (90.6%) | 95.1% (88.5%) | 17.9% (99.3%) |

- Raw-score cut-offs for MiniLM-L6 int8: 2.14 (1% false, wrong paragraph), -1.34 (5%), 8.68 (5%, "impossible").
- Weights: [npm kontexta-reranker-model](https://registry.npmjs.org/kontexta-reranker-model/latest) and [npm vine-context-embedder-linux-x64](https://registry.npmjs.org/vine-context-embedder-linux-x64/latest).

**Published work on abstaining** ([Kamath et al. 2020](https://arxiv.org/pdf/2006.09462); BERT-base reader, half the test questions from unseen domains)
- Keeping accuracy at 80%, raw reader confidence answers 48% of questions; a small random-forest calibrator answers 56%. At 90% accuracy: 21% vs 29%.
- The calibrator uses seven features: passage length, answer length and the top five probabilities. It was given 1,600 in-domain and 1,600 other-domain training examples.
- Confidence barely detects unanswerable questions: 54.0 for the calibrator against 48.9 for always guessing the majority.

**QNLI**
- `cross-encoder/qnli-electra-base` scores whether a paragraph can answer a question; Apache-2.0, ~0.1B parameters, trained on GLUE QNLI, which is derived from SQuAD. The card gives no accuracy — [card](https://huggingface.co/cross-encoder/qnli-electra-base)

**Other rerankers**
- `mixedbread-ai/mxbai-rerank-xsmall-v1`: Apache-2.0, quantized ONNX 87.2 MB — [files](https://huggingface.co/mixedbread-ai/mxbai-rerank-xsmall-v1/tree/main/onnx)
- **Non-commercial:** `jinaai/jina-reranker-v2-base-multilingual` is CC-BY-NC-4.0 — [card](https://huggingface.co/jinaai/jina-reranker-v2-base-multilingual)

### Inferences
- Suggested design: pick the sentence with MiniLM-L6 int8 and use its score as the main gate, not word overlap. Keep hard rules for what it misses (entity, number, year and negation mismatches; expected answer type).
- Use two cut-offs: a high score answers directly; a middle score shows the passage with "this may help"; a low score declines.
- Set cut-offs on the app's own questions, including near-miss unanswerable ones. The values above will not transfer as they are.

### Gaps
- bge-reranker size and licence, L-12 speed, and other jina models were not verified.
- The [Sentence Transformers model table](https://www.sbert.net/docs/cross_encoder/pretrained_models.html) (QNLI accuracy, MS MARCO scores) could not be opened: the fetch needed a permission that was not granted.
- No test combined a cross-encoder with a SQuAD 2.0 reader, the likeliest fix for near-miss questions.
- MS MARCO training-data terms were not checked. Check before commercial use.

## 3. Does rephrasing or cleaning the question help?

### Takeaway
Typos, lost punctuation and speech errors measurably hurt readers, and cheap cleaning recovers part of it. The cross-encoder barely needs well-formed questions, but typos still cost it coverage.

### Cited Findings
- BERT reader F1 falls from 84.7 to 81.8 with natural typos, 73.6 with heavy synthetic typos and 67.1 with real speech recognition — [NoiseQA](https://arxiv.org/pdf/2102.08345)
- Removing all punctuation costs BERT 5.1 F1. Adding a final "?" to speech input gains 6.5; a spellchecker on typed input gains 1.4 — [NoiseQA](https://arxiv.org/pdf/2102.08345)
- Local test, MiniLM-L6 int8:

| Question form | Right sentence on top | Answered at 1% false (wrong paragraph) |
|---|---|---|
| Original | 87.6% | 84.2% |
| Lower-case, no "?" | 88.0% | 71.7% |
| Keywords only | 86.0% | 73.4% |
| One typo | 86.5% | 60.6% |

### Inferences
- Before scoring: fix spelling against the document vocabulary, restore the question word, add "?". Score both the original and the cleaned form and keep the higher score; re-tune the cut-off, since taking a maximum raises false answers.
- The 1% column rests on about 7 false answers, so it is noisy.

### Gaps
- No evidence was found on turning a question into a statement before a reader sees it. Treat that step as unproven and test it.

## 4. Small local generative models for rewriting

### Takeaway
Feasible as an optional extra, not a default step on 2 CPUs. Ollama's OpenAI-compatible endpoint covers what a rewriter needs.

### Cited Findings
- On **8-core** servers: Qwen3.5-0.8B (BF16) generates 18.7 tokens/s and Qwen3.5-2B (Q4) 20.2. A 1,000-token prompt adds about 2-15 s before the first token — [Hostinger](https://www.hostinger.com/blog/slm-cpu-benchmark/) (vendor blog)
- Ollama `/v1/chat/completions` supports `temperature`, `seed`, `stop`, `max_tokens`, `response_format`, `tools`, `reasoning_effort` and streaming. It does not support `tool_choice`, `logit_bias`, `n` or logprobs — [Ollama docs](https://docs.ollama.com/api/openai-compatibility)
- Context size cannot be set through that endpoint; it needs a Modelfile with `num_ctx` — [Ollama docs](https://docs.ollama.com/api/openai-compatibility)
- `reasoning_effort: "none"` switches thinking off on models with a simple on/off setting — [Ollama docs](https://docs.ollama.com/api/openai-compatibility)

### Inferences
- With 2 cores, expect clearly slower than the 8-core figures: likely several seconds per rewrite. Keep prompts short, cap output near 40 tokens, set a timeout and fall back to rules.

### Gaps
- No 2-CPU speed or query-rewriting quality figures were found for Qwen, Gemma, Llama, Phi or SmolLM, and their licences were not verified. The [Ollama Qwen3 page](https://ollama.com/library/qwen3) needed a permission that was not granted.

## 5. Getting the weights without huggingface.co

### Takeaway
Two npm packages contain usable cross-encoder weights. No QA reader was found on PyPI or npm.

### Cited Findings
- [`kontexta-reranker-model` 1.1.0](https://registry.npmjs.org/kontexta-reranker-model/latest) (npm, Apache-2.0, 115 MB unpacked). Opened and run:
  - `package/models/Xenova/ms-marco-MiniLM-L-6-v2/onnx/model.onnx`, 90,992,115 bytes, sha256 `c623d0bcb99f4622beb413eaef00cfbe5db20df9f1dd982da4b4f26022881870`, plus `tokenizer.json`
  - `package/models/Xenova/all-MiniLM-L6-v2/onnx/model_quantized.onnx`, 22,972,370 bytes (sentence embeddings)
- [`vine-context-embedder-linux-x64` 0.2.3](https://registry.npmjs.org/vine-context-embedder-linux-x64/latest) (npm, Apache-2.0): `ms-marco-TinyBERT-L-2-v2/model_quantized.onnx` (4,496,298 bytes) and `bge-small-en-v1.5/model_quantized.onnx` (34,014,426 bytes). Its native binary was not run.
- On Hugging Face, `cross-encoder/ms-marco-MiniLM-L6-v2` is Apache-2.0, with int8 files of 23.2 MB for AVX2, AVX-512 and ARM64 — [files](https://huggingface.co/cross-encoder/ms-marco-MiniLM-L6-v2/tree/main/onnx)
- These packages are code only; their files are too small to hold weights: [FlashRank](https://pypi.org/project/FlashRank/) (0.01 MB), [fastembed](https://pypi.org/project/fastembed/) (0.19 MB), [rerankers](https://pypi.org/project/rerankers/) (0.05 MB).

### Inferences
- Simplest route: download the kontexta tarball at build time, check the sha256, run `onnxruntime.quantization.quantize_dynamic` (QInt8) to get the 23 MB file tested above, and load it with `onnxruntime` and `tokenizers`.
- Pin `tokenizers<1`: version 1.0.1 has no `enable_truncation`/`enable_padding`, and the test script failed until pinned.

### Gaps
- The sha256 was computed from the npm file, not compared with Hugging Face (blocked here).
- npm and PyPI were searched by keyword only; GitHub releases were not searched for a QA reader.
