# System prompt design and prompt management for grounded, cited QA across LLM providers

## What do the official guides recommend, and where do they disagree?

### Takeaway
The providers agree on a detailed system/developer prompt with clearly delimited sections and a stable prefix. They differ on where context goes, how hard to push examples, and what they document about citations, so keep one logical prompt with a thin renderer per provider.

### Cited Findings

Anthropic
- A role set in the system prompt, even one sentence, helps focus behavior; use consistent, descriptive XML tags to separate instructions, context, examples and inputs, e.g. indexed `<document>` inside `<documents>` — [Claude best practices](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices)
- For 20k+ token inputs, put documents above the instructions and query; Anthropic reports up to 30% quality gain in its tests from query-at-end. Wrap each document with source and content subtags, and ask for relevant quotes first — [Claude best practices](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices)
- Use 3–5 relevant, diverse, tagged examples; state what to do instead of what not to do — [Claude best practices](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices)
- Newer models over-react to forceful wording ("CRITICAL", "MUST"); soften it and drop "if in doubt" rules — [Claude best practices](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices)
- History should be append-only: on models with preserved thinking, editing earlier turns or rebuilding the system prompt/tools can invalidate thinking blocks and cause a 400; use mid-conversation system messages. Last-turn prefill is unsupported from Claude 4.6 on — [Claude best practices](https://platform.claude.com/docs/en/build-with-claude/prompt-engineering/claude-prompting-best-practices)
- Native Citations: plain text and PDF documents are auto-chunked into sentences; "custom content" documents are not re-chunked, so each supplied block is the smallest citable unit. Returned pointers are guaranteed valid, and `cited_text` does not count as output tokens — [Claude Citations](https://platform.claude.com/docs/en/build-with-claude/citations)
- Citations cannot be combined with structured outputs (400 error); they do work with prompt caching and batch — [Claude Citations](https://platform.claude.com/docs/en/build-with-claude/citations)

OpenAI
- `developer` messages carry rules and business logic, `user` messages carry inputs. `instructions` covers single-turn guidance; for multi-turn, put guidance in the first developer message — [OpenAI prompt engineering](https://developers.openai.com/api/docs/guides/prompt-engineering.md)
- Suggested order: Identity, Instructions, Examples, Context (may vary by model). Markdown for hierarchy, XML tags (with metadata attributes) for document boundaries — [OpenAI prompt engineering](https://developers.openai.com/api/docs/guides/prompt-engineering.md)
- Per-request context such as RAG results goes near the end; diverse few-shot input/output pairs go in the developer message; JSON conforming to a schema comes from Structured Outputs — [OpenAI prompt engineering](https://developers.openai.com/api/docs/guides/prompt-engineering.md)
- The general guide does not cover citations — [OpenAI prompt engineering](https://developers.openai.com/api/docs/guides/prompt-engineering.md)

Google Gemini
- Put critical constraints, persona and output format in the system instruction or at the very start; use XML tags or Markdown headings, one style per prompt; define ambiguous terms — [Gemini prompting strategies](https://ai.google.dev/gemini-api/docs/prompting-strategies.md.txt)
- For long context, supply all context first and the question last, optionally bridged by a phrase like "Based on the information above" — [Gemini prompting strategies](https://ai.google.dev/gemini-api/docs/prompting-strategies.md.txt)
- Recommends always including few-shot examples, consistently formatted, but not so many that the model overfits — [Gemini prompting strategies](https://ai.google.dev/gemini-api/docs/prompting-strategies.md.txt)
- Offers an optional strict grounding clause (answer only from supplied context), plus current-date and knowledge-cutoff clauses for Gemini 3 Flash — [Gemini prompting strategies](https://ai.google.dev/gemini-api/docs/prompting-strategies.md.txt)
- Keep temperature at default on Gemini 3.x (lower values can cause looping). Use the API's structured output for complex JSON schemas — [Gemini prompting strategies](https://ai.google.dev/gemini-api/docs/prompting-strategies.md.txt)

xAI
- Write a detailed system prompt covering task, expectations and edge cases; label context with XML tags or Markdown headings; drop irrelevant context — [xAI Grok Code guide](https://docs.x.ai/docs/guides/grok-code-prompt-engineering)
- Use native tool calling rather than XML tool outputs; do not alter earlier history, which causes cache misses — [xAI Grok Code guide](https://docs.x.ai/docs/guides/grok-code-prompt-engineering)

### Inferences
- Disagreements: (1) Placement. Anthropic and Gemini say long documents then question last; OpenAI says context near the end after instructions and examples. A layout that satisfies all three: stable system/developer prompt (identity, rules, output contract, examples), then retrieved context, then the question last. Anthropic's "above instructions" is met only if key answering instructions are briefly restated after the documents or placed in the user turn; test this. (2) Examples: Gemini says always; Anthropic says 3–5; others say use diverse ones. (3) Sampling settings are provider-specific, so keep them out of shared defaults.
- Citations must be portable: give every retrieved chunk/entity a stable ID, ask for `[id]` markers, and validate in code that each cited ID was actually supplied. Claude native citations can be an adapter-level upgrade, but not on calls that need a JSON schema (extraction, intent).
- Per-prompt shape: extraction and intent classification should use native schema-constrained output with an explicit "unknown/none" value; summarization and answering should mark retrieved text as data; follow-up rewriting should get only recent turns and return just the standalone query; answering needs an explicit "not found in the sources" path. These are design suggestions, not provider statements.

### Gaps
- The xAI page found is specific to grok-code-fast-1 (an older coding model). I found no general current Grok prompting guide, and nothing from xAI on grounding, citations, refusal or long-context placement.
- Provider-specific guidance for OpenAI's newest models (GPT-5.x prompting guides appear in search results) was not fetched.
- No official guidance fetched that is specific to knowledge-graph extraction, community summarization, intent classification or follow-up rewriting.
- Refusal/abstention design is barely covered in the pages read; no measured data on abstention wording.
- OpenAI and Gemini structured-output and citation/grounding API docs were not fetched. Gemini's page was a stored copy dated 2026-11-03; OpenAI's 2026-12-22.

## What is the instruction hierarchy, and how well do models follow it?

### Takeaway
Higher-privilege instructions are meant to override lower ones, but compliance is far from reliable and drops for tool/document-level conflicts and many-tier setups. Treat hierarchy as a soft preference, not an enforcement mechanism.

### Cited Findings
- IH-Benchmark (32 model configurations, five runs each, seven constraint categories): compliance ranged 32.9%–97.8%; system-over-user averaged 84.6%, user-over-tool 69.6%; aggregate scores can hide weak conflict types — [IH-Benchmark, arXiv 2607.25987](https://arxiv.org/abs/2607.25987v1)
- "Constraint hardening" in the prompt helped, but the effect varied by model and delivery channel — [IH-Benchmark](https://arxiv.org/abs/2607.25987v1)
- ManyIH-Bench (853 agentic tasks, up to 12 privilege levels): frontier models reached only about 40% accuracy as conflicts scale — [Many-Tier IH, arXiv 2604.09443](https://arxiv.org/abs/2604.09443)

### Inferences
- Use only a few tiers (system, user, retrieved data), and avoid prompts that create internal conflicts.
- The eval suite should include conflict cases per provider/model: user vs system, and document text vs user.

### Gaps
- **Blocked URL: https://model-spec.openai.com/** — the fetch needed a permission that was not answered, so I did not fetch the Model Spec by this or any other route. No Model Spec claims (authority levels, untrusted-data rule, version date) are verified here. This is a hole the report writer should flag.
- OpenAI's instruction-hierarchy paper was not fetched. Other potentially relevant papers seen only as search links: [IHEval](https://arxiv.org/pdf/2502.08745), [multilingual IH compliance](https://arxiv.org/pdf/2607.23545).
- Neither benchmark summary gave per-model figures for current production models.

## Which prompt-injection defences are recommended, and what are their measured limits?

### Takeaway
Delimiting and marking untrusted content is worth doing, but prompt-level defences and detectors have been broken by adaptive attacks at very high rates. Safety has to come from what the application lets model output do.

### Cited Findings
- OWASP LLM01 lists: constrain model behavior in the system prompt; define output formats and validate with deterministic code; filter input/output and check groundedness/relevance; least privilege with tokens held in app code; human approval for high-risk actions; segregate and mark external content; adversarial testing — [OWASP LLM01](https://raw.githubusercontent.com/OWASP/www-project-top-10-for-large-language-model-applications/main/2_0_vulns/LLM01_PromptInjection.md)
- OWASP says it is unclear whether any fool-proof prevention exists — [OWASP LLM01](https://raw.githubusercontent.com/OWASP/www-project-top-10-for-large-language-model-applications/main/2_0_vulns/LLM01_PromptInjection.md)
- Against Spotlighting and Prompt Sandwiching, static AgentDojo attacks succeeded as rarely as ~1%, while search-based adaptive attacks exceeded 95%; human red-teamers also found hundreds of successful attacks (265 and 178 respectively) — [The Attacker Moves Second, arXiv 2510.09023](https://arxiv.org/pdf/2510.09023)
- Same paper: tested detectors (Protect AI, PromptGuard, Model Armor) were bypassed over 90% of the time, PIGuard 71%; MetaSecAlign went from 2% static to 96% under search; human red-teaming succeeded on every scenario — [arXiv 2510.09023](https://arxiv.org/pdf/2510.09023)

### Inferences
- For a local GraphRAG app, ingested documents are the main injection path, and injected text can persist into extracted entities, relations and community summaries. Treat graph-derived text as untrusted at answer time too.
- Minimum set: delimit and label retrieved text as data (escape delimiter look-alikes); give extraction/summarization calls no tools; schema-validate outputs; validate citation IDs; do not auto-render remote links/images from model output; require confirmation for side effects.
- A passing static injection test set is a regression check, not evidence of robustness.

### Gaps
- The attack results are on the models/benchmarks in that paper (2025), not on January 2027 production models; I fetched its first ~100k of ~105k characters.
- No measured results found for injection specifically against GraphRAG indexing pipelines (not searched).
- The [OWASP prompt injection cheat sheet](https://cheatsheetseries.owasp.org/cheatsheets/LLM%5FPrompt%5FInjection%5FPrevention%5FCheat%5FSheet.html) appeared in search but was not fetched.

## What are good practices for prompt versioning, testing, change control and cache-friendly layout?

### Takeaway
Keep prompts in code with review, tests and eval gates, pin model snapshots, and put everything stable ahead of everything variable.

### Cited Findings
- OpenAI advises storing production prompts in application code with typed inputs, code review, tests and normal deployment; small prompt-builder modules near the feature; feature flags for staged rollout; it links a migration path from saved prompt objects into code — [OpenAI prompt engineering](https://developers.openai.com/api/docs/guides/prompt-engineering.md)
- Add fixtures and evals before changing production prompts, rerun them on model upgrades, and pin model snapshots — [OpenAI prompt engineering](https://developers.openai.com/api/docs/guides/prompt-engineering.md)
- Reused instructions, examples and reference material should precede changing input so the prefix caches — [OpenAI prompt engineering](https://developers.openai.com/api/docs/guides/prompt-engineering.md)
- Claude's cache prefix order is tools → system → messages. Changing tools invalidates all; changing the system prompt invalidates system and messages; toggling citations or web search also invalidates — [Claude prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)
- Claude: breakpoint on the last block that is identical across requests (not timestamps or per-request context); up to 4 breakpoints; 20-block lookback; default TTL 5 minutes refreshed on hit, 1-hour TTL writes cost 2x base input; below the model's minimum length nothing is cached and no error is raised; keep JSON key order stable — [Claude prompt caching](https://platform.claude.com/docs/en/build-with-claude/prompt-caching)
- xAI likewise warns that modifying earlier history breaks caching — [xAI Grok Code guide](https://docs.x.ai/docs/guides/grok-code-prompt-engineering)

### Inferences
- Suggested registry: one file per task (extraction, summarization, intent, rewrite, answer) with ID, semantic version, input variables, output schema, per-provider overrides and changelog; log prompt ID+version, model snapshot and parameters with every response and with every indexed graph artifact, so re-indexing decisions are traceable.
- Release gate per provider/model: schema validity, extraction precision/recall on a gold set, intent accuracy, rewrite fidelity, groundedness, citation-ID validity, abstention on unanswerable questions, injection and hierarchy-conflict cases; run repeatedly because outputs vary.
- Keep dates and other volatile values out of the system prompt prefix; append them late.

### Gaps
- Only OpenAI's versioning guidance was collected; no Anthropic, Google or xAI eval/version-management pages, no third-party registry tools, and no research on prompt regression testing.
- Per-model minimum cacheable lengths should be read from the Claude table directly (my fetch summary was ambiguous, and covered only the first 100k of ~137k characters). OpenAI and Gemini cache mechanics (thresholds, TTL, pricing) were not fetched.

## What should not go in a system prompt?

### Takeaway
No secrets and no rules that are the only thing enforcing security. Assume the prompt can be extracted or overridden.

### Cited Findings
- OWASP LLM07: keep credentials, connection strings, passwords, API/auth keys, database names, user roles, permission structures, internal limits/decision logic and sensitive architecture out of system prompts — [OWASP LLM07:2025](https://genai.owasp.org/llmrisk/llm072025-system-prompt-leakage/)
- The deeper risk is not disclosure itself but delegating authorization or session management to the LLM; do not use the prompt as a security control — [OWASP LLM07:2025](https://genai.owasp.org/llmrisk/llm072025-system-prompt-leakage/)
- Mitigate with secrets stored where the model cannot reach them, output guardrails outside the LLM, deterministic authorization, and least-privilege separation of agents — [OWASP LLM07:2025](https://genai.owasp.org/llmrisk/llm072025-system-prompt-leakage/)

### Inferences
- Access filtering for documents/graph nodes belongs in the retrieval query, before text reaches the model.
- Prompts can safely live in the repository if written on the assumption that users may read them.

### Gaps
- OWASP lists here are the 2025 edition; I did not check whether a newer edition had been published by January 2027.
