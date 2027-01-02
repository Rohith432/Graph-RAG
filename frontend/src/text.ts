import type { Assertion, Claim, GraphPath } from "./api";

// ---------- citations ----------
export type Piece = { type: "text"; text: string } | { type: "cite"; n: number };

/** Splits `a [1][2] b [3, 4]` into text and citation pieces. Numbers without a citation stay as plain text. */
export function splitCitations(text: string, known: ReadonlySet<number>): Piece[] {
  const out: Piece[] = [];
  const push = (t: string) => {
    const last = out.at(-1);
    if (!t) return;
    if (last?.type === "text") last.text += t;
    else out.push({ type: "text", text: t });
  };
  let end = 0;
  for (const m of text.matchAll(/\[(\d+(?:\s*,\s*\d+)*)\]/g)) {
    const ns = m[1]!.split(",").map(Number);
    if (!ns.every((n) => known.has(n))) continue;
    push(text.slice(end, m.index));
    for (const n of ns) out.push({ type: "cite", n });
    end = m.index + m[0].length;
  }
  push(text.slice(end));
  return out;
}

export interface Segment {
  text: string;
  kind: Claim["kind"] | null;
}

/** Marks which parts of the answer are which claim. Claims that are not in the text verbatim are returned separately. */
export function segmentAnswer(text: string, claims: Claim[]): { segments: Segment[]; unplaced: Claim[] } {
  const spans: { start: number; end: number; kind: Claim["kind"] }[] = [];
  const unplaced: Claim[] = [];
  for (const c of claims) {
    let at = c.text ? text.indexOf(c.text) : -1;
    while (at >= 0 && spans.some((s) => at < s.end && at + c.text.length > s.start)) at = text.indexOf(c.text, at + 1);
    if (at < 0) unplaced.push(c);
    else spans.push({ start: at, end: at + c.text.length, kind: c.kind });
  }
  spans.sort((a, b) => a.start - b.start);
  const segments: Segment[] = [];
  let pos = 0;
  for (const s of spans) {
    if (s.start > pos) segments.push({ text: text.slice(pos, s.start), kind: null });
    segments.push({ text: text.slice(s.start, s.end), kind: s.kind });
    pos = s.end;
  }
  if (pos < text.length) segments.push({ text: text.slice(pos), kind: null });
  return { segments, unplaced };
}

// ---------- highlight ----------
/** Finds a quote in a passage: exactly, else ignoring differences in white space. */
export function findQuote(text: string, quote: string): [number, number] | null {
  const q = quote.trim();
  if (!q) return null;
  const at = text.indexOf(q);
  if (at >= 0) return [at, at + q.length];
  const pattern = q
    .split(/\s+/)
    .map((w) => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"))
    .join("\\s+");
  const m = new RegExp(pattern).exec(text);
  return m ? [m.index, m.index + m[0].length] : null;
}

// ---------- plain-language labels ----------
const ACRONYMS: Record<string, string> = { ceo: "CEO", id: "ID", llm: "language model", ocr: "OCR", url: "URL" };
export const humanize = (s: string) =>
  s
    .toLowerCase()
    .split(/[_\s]+/)
    .map((w) => ACRONYMS[w] ?? w)
    .join(" ");
export const sentence = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

export const typeLabel = (type: string) => sentence(humanize(type));
export const relationLabel = (relation: string) => (relation === "OTHER" ? "other stated link" : humanize(relation));
export function predicate(a: Pick<Assertion, "relation" | "raw_predicate" | "polarity">): string {
  const base = a.relation === "OTHER" ? a.raw_predicate : humanize(a.relation);
  return a.polarity === "negative" ? `${base} (stated as not true)` : base;
}

const LEGS: Record<string, string> = {
  bm25: "keyword search",
  keyword: "keyword search",
  lexical: "keyword search",
  fts: "keyword search",
  dense: "meaning search",
  vector: "meaning search",
  ppr: "graph ranking",
  graph: "graph ranking",
  path: "graph path",
  paths: "graph path",
  community: "topic group",
  communities: "topic group",
};
export const legLabel = (leg: string) => LEGS[leg.toLowerCase()] ?? humanize(leg);

const PROVIDERS: Record<string, string> = { anthropic: "Anthropic", openai: "OpenAI", google: "Google", xai: "xAI", openrouter: "OpenRouter" };
export const providerLabel = (p: string) => PROVIDERS[p] ?? p;

export function place(x: { page: number | null; page_end?: number | null; section: string | null }): string {
  const page = x.page === null ? "" : x.page_end && x.page_end !== x.page ? `pages ${x.page} to ${x.page_end}` : `page ${x.page}`;
  return [page, x.section ? `section “${x.section}”` : ""].filter(Boolean).join(", ");
}

/** Does hop i of a path read from entity i to entity i+1, or the other way round? */
export const hopForward = (p: GraphPath, i: number) => p.assertions[i]?.subject_id === p.entity_ids[i];

// ---------- numbers ----------
const int = new Intl.NumberFormat("en");
export const num = (n: number | null | undefined) => (n === null || n === undefined ? "–" : int.format(n));
export const count = (n: number, one: string, many = `${one}s`) => `${int.format(n)} ${n === 1 ? one : many}`;
export const percent = (x: number) => `${Math.round(x * 100)}%`;
export const duration = (ms: number) => (ms >= 10_000 ? `${(ms / 1000).toFixed(0)} s` : ms >= 1000 ? `${(ms / 1000).toFixed(1)} s` : ms >= 10 ? `${ms.toFixed(0)} ms` : `${ms.toFixed(1)} ms`);
export const bytes = (b: number) => (b >= 1e6 ? `${(b / 1e6).toFixed(1)} MB` : b >= 1e3 ? `${(b / 1e3).toFixed(0)} KB` : `${b} bytes`);
export const cost = (c: number | null | undefined) => (c === null || c === undefined ? "unknown" : `$${c.toFixed(4)}`);
export function when(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
}

export function day(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString(undefined, { dateStyle: "medium" });
}

// ---------- graph ----------
/** Entities at the end of a visible relationship, and the chosen one. */
export function linkedOnly<N extends { id: string }>(nodes: N[], edges: { source: string; target: string }[], chosen: string | null): N[] {
  const ends = new Set(edges.flatMap((e) => [e.source, e.target]));
  return nodes.filter((n) => ends.has(n.id) || n.id === chosen);
}
