// Typed client for docs/API_CONTRACT.md. Field names mirror backend/graphrag/models.py.

export const MODES = ["auto", "local", "global", "multi_hop", "hybrid", "vector", "keyword"] as const;
export type Mode = (typeof MODES)[number];

export interface Chunk {
  id: string;
  document_id: string;
  ordinal: number;
  text: string;
  sha256: string;
  page: number | null;
  page_end: number | null;
  section: string | null;
  kind: string;
  token_count: number;
}

export interface Entity {
  id: string;
  type: string;
  name: string;
  aliases: string[];
  mention_count: number;
  document_count: number;
  degree: number;
  community_id: string | null;
}

export interface Evidence {
  id: string;
  assertion_id: string;
  document_id: string;
  document_title: string;
  chunk_id: string;
  page: number | null;
  section: string | null;
  quote: string;
  confidence: number;
  extractor: string;
  origin?: "text" | "title";
}

export interface Assertion {
  id: string;
  subject_id: string;
  subject: string;
  relation: string;
  raw_predicate: string;
  object_id: string | null;
  object: string;
  literal: boolean;
  polarity: string;
  role: string | null;
  valid_from: string | null;
  valid_to: string | null;
  status: "active" | "disputed" | "superseded";
  confidence: number;
  support: number;
  evidence: Evidence[];
}

export interface Conflict {
  id: string;
  kind: string;
  reason: string;
  assertions: Assertion[];
}

export interface Community {
  id: string;
  level: number;
  parent_id: string | null;
  title: string;
  summary: string;
  summary_kind: "extractive" | "llm";
  entity_ids: string[];
  evidence_ids: string[];
  size: number;
}

export interface ScoredChunk {
  chunk: Chunk;
  document_title: string;
  score: number;
  sources: Record<string, number>;
}

export interface GraphPath {
  entity_ids: string[];
  entities: string[];
  assertions: Assertion[];
  score: number;
}

export interface LinkedEntity {
  entity: Entity;
  matched_text: string;
  method: "exact" | "alias" | "fuzzy" | "embedding";
  score: number;
}

export interface TraceStep {
  stage: string;
  ms: number;
  cache_hit: boolean | null;
  detail: Record<string, unknown>;
}

export interface RetrievalResult {
  question: string;
  mode: string;
  entities: LinkedEntity[];
  chunks: ScoredChunk[];
  assertions: Assertion[];
  paths: GraphPath[];
  communities: Community[];
  top_dense_score: number | null;
  term_coverage: number | null;
  trace: TraceStep[];
}

export interface Citation {
  n: number;
  document_id: string;
  document_title: string;
  chunk_id: string;
  page: number | null;
  section: string | null;
  quote: string;
}

export interface Claim {
  text: string;
  kind: "explicit" | "inferred";
  citations: number[];
}

export interface Answer {
  question: string;
  text: string;
  abstained: boolean;
  abstain_reason: string | null;
  claims: Claim[];
  citations: Citation[];
  conflicts: Conflict[];
  generator: string;
  dropped_claims: number;
}

export interface Usage {
  provider: string;
  model: string;
  input_tokens: number;
  cached_tokens: number;
  cache_write_tokens: number;
  output_tokens: number;
  cost_usd: number | null;
}

export interface QueryResponse {
  answer: Answer;
  retrieval: RetrievalResult;
  trace: TraceStep[];
  usage: Usage[];
  answer_cache_hit: boolean;
  total_ms: number;
  intent?: Intent | null;
  understanding?: Understanding | null;
  turn?: TurnInfo | null;
}

/** How the typed question was read before the search. */
export interface Understanding {
  original: string;
  question: string;
  corrections: [string, string][];
  alternatives: string[];
  method: "none" | "rules" | "llm";
}

export interface Intent {
  gate: "question" | "small_talk" | "app_help" | "remember" | "recall" | "forget" | "feedback";
  route: "lookup" | "multi_hop" | "overview" | "list";
  needs_history: boolean;
  comparison: boolean;
  temporal: boolean;
  score: number;
  margin: number;
  source: "rule" | "model" | "llm" | "default";
  reason: string;
}

export interface UserFact {
  id: string;
  text: string;
  created_at: string;
  expires_at: string | null;
}

export interface Rewrite {
  original: string;
  standalone: string;
  changed: boolean;
  method: "none" | "rules" | "focus" | "llm";
  carried: string[];
  used_facts: string[];
  clarify: string | null;
  /** Possible answers to `clarify`. Not in the backend model yet. */
  options?: string[];
}

export interface TurnInfo {
  conversation_id: string;
  turn_id: string;
  ordinal: number;
  intent: Intent;
  rewrite: Rewrite;
}

export interface Turn {
  id: string;
  conversation_id: string;
  ordinal: number;
  question: string;
  standalone: string;
  intent: Intent;
  focus: string[];
  document_ids: string[];
  answer: Answer | null;
  withheld: "deleted" | "no_access" | null;
  created_at: string;
  /** Not in the backend model yet. Without it a reopened turn cannot name the facts it used. */
  rewrite?: Rewrite | null;
}

export interface Conversation {
  id: string;
  title: string;
  created_at: string;
  updated_at: string;
  turn_count: number;
}

export interface Meta {
  provider: string;
  models: Record<string, string>;
  embedder: string;
  entity_types: string[];
  relations: { name: string; description: string; functional: boolean; symmetric: boolean }[];
  index_version: number | string;
  principal: { name: string; groups: string[]; is_admin: boolean };
  counts: { documents: number; chunks: number; entities: number; assertions: number; conflicts: number };
  sends_text_to_cloud: boolean;
  /** Days a conversation is kept after its last question. 0 keeps it until the user deletes it. */
  conversation_days?: number;
}

export interface Job {
  id: string;
  kind: string;
  document_id: string | null;
  filename: string | null;
  status: "queued" | "running" | "done" | "failed" | "skipped";
  stage: string | null;
  progress: number;
  error: string | null;
  detail: { timings_ms?: Record<string, number>; cache_hits?: Record<string, number>; counts?: Record<string, number> };
  created_at: string;
  updated_at: string;
}

export interface DocumentRow {
  id: string;
  filename: string;
  title: string;
  media_type: string;
  size_bytes: number;
  access_group: string;
  doc_date: string | null;
  metadata: Record<string, unknown>;
  warnings: string[];
  chunk_count: number;
  entity_count: number;
  assertion_count: number;
  created_at: string;
  updated_at: string;
}

export interface DeletionPreview {
  entities_removed: number;
  entities_kept: number;
  assertions_removed: number;
  assertions_kept: number;
}

export interface GraphNode {
  id: string;
  name: string;
  type: string;
  degree: number;
  community_id: string | null;
  mention_count: number;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  relation: string;
  confidence: number;
  support: number;
  status: Assertion["status"];
}

export interface GraphView {
  nodes: GraphNode[];
  edges: GraphEdge[];
  truncated: boolean;
}

export interface EntityDetail {
  entity: Entity;
  mentions: {
    document_id: string;
    document_title: string;
    chunk_id: string;
    page: number | null;
    surface: string;
    context: string;
  }[];
  assertions: Assertion[];
  possible_same_as: { entity: Entity; score: number; reason: string }[];
}

export interface CacheStage {
  entries: number;
  bytes: number;
  hits: number;
  misses: number;
  hit_rate: number;
  saved_ms: number;
  avoided_llm_calls: number;
}

/** Usage rows carry token counts plus whatever they are grouped by (task, provider, model). */
export type UsageRow = Partial<Usage> & { task?: string; calls?: number; ts?: string };

export interface UsageReport {
  totals: UsageRow;
  by_task: UsageRow[];
  by_model: UsageRow[];
  recent: UsageRow[];
}

export class ApiError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
  }
}

let token: string | null = null;
let onUnauthorized: () => void = () => {};

export function configure(newToken: string | null, unauthorized: () => void) {
  token = newToken;
  onUnauthorized = unauthorized;
}

type Query = Record<string, string | number | boolean | null | undefined>;

async function call<T>(method: string, path: string, opts: { query?: Query; body?: BodyInit; json?: unknown; signal?: AbortSignal } = {}): Promise<T> {
  const params = new URLSearchParams();
  for (const [k, v] of Object.entries(opts.query ?? {})) if (v !== null && v !== undefined && v !== "") params.set(k, String(v));
  const headers: Record<string, string> = {};
  if (token) headers["X-GraphRAG-Token"] = token;
  if (opts.json !== undefined) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(`/api${path}${params.size ? `?${params}` : ""}`, {
      method,
      headers,
      body: opts.json !== undefined ? JSON.stringify(opts.json) : opts.body,
      signal: opts.signal,
    });
  } catch (e) {
    if (e instanceof DOMException && e.name === "AbortError") throw e;
    throw new ApiError(0, "The GraphRAG server did not respond. Check that it is running on this computer, then try again.");
  }
  const data: unknown = await res.json().catch(() => null);
  if (!res.ok) {
    if (res.status === 401) onUnauthorized();
    throw new ApiError(res.status, errorMessage(data, res.status));
  }
  return data as T;
}

/** RFC 9457: `detail` is the message to show, `title` the general kind. FastAPI's own 422 has a list of field errors. */
export function errorMessage(data: unknown, status: number): string {
  const { detail, title } = (data ?? {}) as { detail?: unknown; title?: unknown };
  if (typeof detail === "string" && detail) return detail;
  if (Array.isArray(detail)) {
    const parts = detail.map((d) => (d as { msg?: string }).msg).filter(Boolean);
    if (parts.length) return parts.join(". ");
  }
  if (typeof title === "string" && title) return `${title}.`;
  return `The server could not complete the request (status ${status}).`;
}

const id = encodeURIComponent;

export const api = {
  meta: (signal?: AbortSignal) => call<Meta>("GET", "/meta", { signal }),
  /** Without a conversation id nothing is stored. */
  query: (question: string, mode: Mode, use_cache: boolean, conversationId: string | null, signal?: AbortSignal) =>
    call<QueryResponse>("POST", "/query", { json: { question, mode, top_k: null, use_cache, conversation_id: conversationId ?? undefined }, signal }),

  conversations: (signal?: AbortSignal) => call<{ conversations: Conversation[] }>("GET", "/conversations", { signal }),
  createConversation: (title: string, signal?: AbortSignal) => call<Conversation>("POST", "/conversations", { json: { title }, signal }),
  conversation: (convId: string, signal?: AbortSignal) =>
    call<{ conversation: Conversation; turns: Turn[] }>("GET", `/conversations/${id(convId)}`, { signal }),
  renameConversation: (convId: string, title: string) => call<Conversation>("PATCH", `/conversations/${id(convId)}`, { json: { title } }),
  deleteConversation: (convId: string) => call<null>("DELETE", `/conversations/${id(convId)}`),
  deleteAllConversations: () => call<{ removed: number }>("DELETE", "/conversations"),
  exportConversations: () => call<unknown>("GET", "/conversations/export"),
  facts: (signal?: AbortSignal) => call<{ facts: UserFact[] }>("GET", "/memory", { signal }),
  deleteFact: (factId: string) => call<null>("DELETE", `/memory/${id(factId)}`),

  chunk: (chunkId: string, signal?: AbortSignal) =>
    call<{ chunk: Chunk; document_title: string }>("GET", `/chunks/${id(chunkId)}`, { signal }),

  documents: (q: string, signal?: AbortSignal) => call<{ documents: DocumentRow[] }>("GET", "/documents", { query: { q }, signal }),
  document: (docId: string, signal?: AbortSignal) =>
    call<{ document: DocumentRow; chunks: Chunk[] }>("GET", `/documents/${id(docId)}`, { signal }),
  upload: (files: File[], accessGroup: string) => {
    const body = new FormData();
    for (const f of files) body.append("files", f);
    body.append("access_group", accessGroup);
    return call<{ jobs: Job[] }>("POST", "/documents", { body });
  },
  deletionPreview: (docId: string, signal?: AbortSignal) =>
    call<DeletionPreview>("GET", `/documents/${id(docId)}/deletion-preview`, { signal }),
  deleteDocument: (docId: string) => call<{ job: Job }>("DELETE", `/documents/${id(docId)}`),
  reindex: (docId: string) => call<{ job: Job }>("POST", `/documents/${id(docId)}/reindex`),
  jobs: (signal?: AbortSignal) => call<{ jobs: Job[] }>("GET", "/jobs", { signal }),

  graph: (query: { types?: string; relations?: string; community?: string; limit?: number }, signal?: AbortSignal) =>
    call<GraphView>("GET", "/graph", { query, signal }),
  neighborhood: (entityId: string, signal?: AbortSignal) =>
    call<GraphView>("GET", `/graph/neighborhood/${id(entityId)}`, { query: { depth: 1 }, signal }),
  entities: (q: string, signal?: AbortSignal) => call<{ entities: Entity[] }>("GET", "/entities", { query: { q, limit: 12 }, signal }),
  entity: (entityId: string, signal?: AbortSignal) => call<EntityDetail>("GET", `/entities/${id(entityId)}`, { signal }),
  assertion: (assertionId: string, signal?: AbortSignal) => call<Assertion>("GET", `/assertions/${id(assertionId)}`, { signal }),
  conflicts: (signal?: AbortSignal) => call<{ conflicts: Conflict[] }>("GET", "/conflicts", { signal }),
  communities: (signal?: AbortSignal) => call<{ communities: Community[] }>("GET", "/communities", { signal }),

  cacheStats: (signal?: AbortSignal) => call<Record<string, CacheStage>>("GET", "/cache/stats", { signal }),
  clearCache: (stage?: string) => call<{ removed: number }>("DELETE", "/cache", { query: { stage } }),
  usage: (signal?: AbortSignal) => call<UsageReport>("GET", "/usage", { signal }),
};
