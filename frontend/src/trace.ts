import type { QueryResponse, TraceStep } from "./api";
import { count } from "./text";

export type StageId = "question" | "entities" | "retrieval" | "structure" | "evidence" | "context" | "generation" | "citations" | "answer" | "other";

interface Stage {
  id: StageId;
  title: string;
  /** Matches backend trace stage names, which are free-form strings. Order matters: first match wins. */
  match?: RegExp;
}

export const STAGES: readonly Stage[] = [
  { id: "question", title: "Your question", match: /rout|intent|classif|rewrit|standalone|clarif|understand/ },
  { id: "entities", title: "Entity identification", match: /entit|link|seed/ },
  { id: "retrieval", title: "Graph and text retrieval", match: /retriev|ppr|rank|graph|bm25|keyword|lexical|fts|dense|vector|embed|local|search|reword/ },
  { id: "structure", title: "Paths and communities", match: /path|hop|communit|global|^steps$/ },
  { id: "evidence", title: "Evidence collection", match: /evidence|fus|rrf|assertion|collect|conflict|chunk|passage/ },
  { id: "context", title: "Context construction", match: /context|prompt|pack|budget/ },
  { id: "generation", title: "Answer generation", match: /generat|llm|synth|extractive|abstain/ },
  { id: "citations", title: "Citation checks", match: /citation|cite|valid|verif/ },
  { id: "answer", title: "Answer" },
];

// The specific words are tested before the general ones, e.g. "community_retrieval" belongs to structure.
const PRIORITY: StageId[] = ["question", "citations", "context", "structure", "evidence", "entities", "generation", "retrieval"];

export function stageOf(name: string): StageId {
  const n = name.toLowerCase();
  return PRIORITY.find((id) => STAGES.find((s) => s.id === id)!.match!.test(n)) ?? "other";
}

/** The response trace may or may not repeat the retrieval steps; show each step once. */
export function allSteps(r: QueryResponse): TraceStep[] {
  const seen = new Set(r.trace.map((s) => s.stage));
  return [...r.retrieval.trace.filter((s) => !seen.has(s.stage)), ...r.trace];
}

export interface PipelineRow {
  id: StageId;
  title: string;
  ms: number | null;
  cache: "hit" | "partial" | "miss" | null;
  steps: TraceStep[];
}

export function pipeline(steps: TraceStep[]): PipelineRow[] {
  const rows: PipelineRow[] = STAGES.map((s) => ({ id: s.id, title: s.title, ms: null, cache: null, steps: [] }));
  const other: PipelineRow = { id: "other", title: "Other steps", ms: null, cache: null, steps: [] };
  for (const step of steps) {
    const id = stageOf(step.stage);
    (rows.find((r) => r.id === id) ?? other).steps.push(step);
  }
  if (other.steps.length) rows.push(other);
  for (const r of rows) {
    if (!r.steps.length) continue;
    r.ms = r.steps.reduce((sum, s) => sum + s.ms, 0);
    const cached = r.steps.map((s) => s.cache_hit).filter((c) => c !== null && c !== undefined);
    if (cached.length) r.cache = cached.every(Boolean) ? "hit" : cached.some(Boolean) ? "partial" : "miss";
  }
  return rows;
}

/** Trace detail as short "name: value" pairs. Nested values are summarised by size. */
export function detailPairs(detail: Record<string, unknown>): [string, string][] {
  return Object.entries(detail)
    .filter(([, v]) => v !== null && v !== undefined)
    .map(([k, v]) => {
      if (Array.isArray(v)) return [k, v.every((x) => typeof x !== "object") && v.length <= 6 ? v.join(", ") || "none" : count(v.length, "item")];
      if (typeof v === "object") return [k, Object.entries(v as object).map(([a, b]) => `${a} ${typeof b === "object" ? "…" : b}`).join(", ") || "none"];
      if (typeof v === "number" && !Number.isInteger(v)) return [k, v.toFixed(3)];
      return [k, String(v)];
    });
}
