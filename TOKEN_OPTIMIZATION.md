# Token use

## In the application
| Measure | How |
|---|---|
| No LLM where code will do | Parsing, chunking, merging, conflicts, communities, ranking, metrics and citation checks are deterministic |
| Model tiers | Small for extraction and summaries, medium for answers, large only if configured. Ids and prices: `backend/graphrag/llm/models.json` |
| Reuse | Extraction is cached by passage content, so a re-index makes no calls and an edit re-extracts only changed passages |
| Provider prompt cache | Instructions and ontology come first and are marked cacheable; the passage or question comes last |
| Bounded context | `GRAPHRAG_CONTEXT_TOKENS` (default 6000), filled by rank, duplicates removed |
| Ledger | Every call, including billed retries: input, cached, cache-write and output tokens, cost, task, model. See Inspect, Token usage |

An unknown price is reported as unknown, never as zero. **No live provider has been called in this project (no key), so there are
no measured token, cost or prompt-cache figures.** A test with a fake provider checks the accounting only.

## While building it
Agents got task briefs and file paths rather than history, returned short reports and wrote results to files. Totals reported
by the agent runtime are in [agents/task_registry.json](agents/task_registry.json); it does not split input from output and gives
no cost. Large totals mostly reflect long tool-using sessions that re-read their own context.
