import type { Answer, Intent, Meta, QueryResponse, Rewrite, Turn } from "./api";
import { count, sentence } from "./text";

/** One question and its reply as shown on the page, whether it was just answered or read back from the server. */
export interface TurnView {
  id: string;
  question: string;
  answer: Answer | null;
  withheld: Turn["withheld"];
  intent: Intent | null;
  standalone: string;
  rewrite: Rewrite | null;
  /** Passages and steps. The server does not store them, so they last until the page is reloaded. */
  response: QueryResponse | null;
  /** False for a single question, which belongs to no conversation. */
  kept: boolean;
}

export const fromTurn = (t: Turn, response: QueryResponse | null = null): TurnView => ({
  id: t.id,
  question: t.question,
  answer: t.withheld ? null : t.answer,
  withheld: t.withheld,
  intent: t.intent,
  standalone: t.standalone,
  rewrite: t.rewrite ?? response?.turn?.rewrite ?? null,
  response: t.withheld ? null : response,
  kept: true,
});

export const fromResponse = (question: string, r: QueryResponse, singleId: string): TurnView => ({
  id: r.turn?.turn_id ?? singleId,
  question,
  answer: r.answer,
  withheld: null,
  intent: r.turn?.intent ?? r.intent ?? null,
  standalone: r.turn?.rewrite.standalone ?? r.understanding?.question ?? question,
  rewrite: r.turn?.rewrite ?? null,
  response: r,
  kept: !!r.turn,
});

/** What the server holds now, with single questions kept in the place where they were asked. */
export function mergeTurns(shown: TurnView[], stored: TurnView[]): TurnView[] {
  const out = [...stored];
  shown.forEach((t, i) => {
    if (t.kept) return;
    const before = shown[i - 1];
    out.splice(before ? out.findIndex((o) => o.id === before.id) + 1 : 0, 0, t);
  });
  return out;
}

const restsOn = (t: TurnView, documentId: string) =>
  !!t.answer?.citations.some((c) => c.document_id === documentId) ||
  !!t.answer?.conflicts.some((c) => c.assertions.some((a) => a.evidence.some((e) => e.document_id === documentId))) ||
  !!t.response?.retrieval.chunks.some((c) => c.chunk.document_id === documentId) ||
  !!t.response?.retrieval.paths.some((p) => p.assertions.some((a) => a.evidence.some((e) => e.document_id === documentId)));

/** Takes the text of a deleted document off the page at once, without waiting for the server. */
export const withoutDocument = (turns: TurnView[], documentId: string): TurnView[] =>
  turns.map((t) => (restsOn(t, documentId) ? { ...t, answer: null, response: null, withheld: "deleted" } : t));

export type ReplyKind = "withheld" | "clarify" | "app" | "told" | "abstained" | "answer";

export function replyKind(t: TurnView): ReplyKind {
  if (t.withheld || !t.answer) return "withheld";
  if (t.rewrite?.clarify) return "clarify";
  if (t.intent?.gate === "recall") return "told";
  if (t.answer.generator === "app") return "app";
  return t.answer.abstained ? "abstained" : "answer";
}

/** False when the app replied by itself: small talk, remembered facts, or a question back. */
export const wasSearched = (t: TurnView) => !t.rewrite?.clarify && t.answer?.generator !== "app" && (!t.intent || t.intent.gate === "question");

/** The question that was searched for, when it differs from what was typed. */
export function searchedFor(t: TurnView): string | null {
  if (!wasSearched(t)) return null;
  const standalone = t.standalone.trim();
  return standalone && standalone !== t.question.trim() ? standalone : null;
}

/** True only when a language model wrote the words of the reply. */
export const writtenByModel = (a: Answer) => !a.abstained && a.generator !== "app" && !a.generator.startsWith("offline");

export const withheldReason = (why: TurnView["withheld"]) =>
  why === "deleted"
    ? "This answer was removed because a document it was based on has been deleted."
    : why === "no_access"
      ? "This answer is hidden because you no longer have access to a document it was based on."
      : "This answer is not available.";

/** What a screen reader hears when a reply arrives. */
export function spoken(t: TurnView): string {
  const kind = replyKind(t);
  if (kind === "withheld") return withheldReason(t.withheld);
  const a = t.answer!;
  if (kind === "clarify") return [t.rewrite!.clarify, ...(t.rewrite!.options ?? [])].join(" ");
  if (kind === "abstained") return `The documents do not contain enough to answer this. ${a.abstain_reason ?? ""}`.trim();
  const text = a.text.replace(/\s*\[\d+(?:\s*,\s*\d+)*\]/g, "");
  return a.citations.length ? `${text} ${count(a.citations.length, "source")}.` : text;
}

export function titleFrom(question: string, max = 60): string {
  const text = question.replace(/\s+/g, " ").trim();
  if (text.length <= max) return text;
  const cut = text.slice(0, max);
  return `${cut.slice(0, cut.lastIndexOf(" ") > max / 2 ? cut.lastIndexOf(" ") : max)}…`;
}

export function retention(meta: Pick<Meta, "conversation_days">): string {
  const days = meta.conversation_days;
  if (days === undefined) return "Conversations are kept on this computer.";
  if (days === 0) return "Conversations are kept on this computer until you delete them.";
  return `Conversations are kept on this computer and deleted ${count(days, "day")} after the last question.`;
}

// ---------- how a message was understood ----------
const GATES: Record<Intent["gate"], string> = {
  question: "a question for the documents",
  small_talk: "small talk",
  app_help: "a question about this app",
  remember: "something to remember",
  recall: "a question about what you told me",
  forget: "something to forget",
  feedback: "feedback on an answer",
};
const ROUTES: Record<Intent["route"], string> = { lookup: "a single fact", multi_hop: "several connected facts", overview: "an overview", list: "a list" };
const DECIDED: Record<Intent["source"], string> = { rule: "a fixed rule", model: "the local classifier", llm: "a language model", default: "the default, because nothing else was sure" };
const METHODS: Record<Rewrite["method"], string> = {
  none: "Searched as you wrote it",
  rules: "Spelling and wording were tidied",
  focus: "Names from earlier in the conversation were added",
  llm: "A language model rewrote it using the conversation",
};

export function understanding(t: TurnView): [string, string][] {
  const { intent: i, rewrite: r } = t;
  const rows: [string, string][] = [];
  if (i) {
    rows.push(["Taken as", sentence(GATES[i.gate])]);
    if (i.gate === "question") {
      rows.push(["Looking for", sentence(ROUTES[i.route])]);
      const flags = [i.needs_history && "depends on earlier questions", i.comparison && "compares things", i.temporal && "asks about time"].filter((f) => f !== false);
      rows.push(["Also noticed", flags.length ? sentence(flags.join(", ")) : "Nothing else"]);
    }
    rows.push(["Decided by", sentence(DECIDED[i.source]) + (i.reason ? ` (${i.reason})` : "")]);
  }
  if (r?.clarify) rows.push(["Not searched", "It was unclear what the message referred to, so the app asked"]);
  else if (i?.gate === "question") {
    const searched = searchedFor(t);
    if (r) rows.push(["Rewriting", METHODS[r.method]]);
    if (r?.carried.length) rows.push(["Names carried over", r.carried.join(", ")]);
    if (r?.used_facts.length) rows.push(["Things you told me", `${r.used_facts.length} used to understand the question`]);
    if (searched) rows.push(["Searched for", searched]);
    const u = t.response?.understanding;
    if (u?.corrections.length) rows.push(["Spelling read as", u.corrections.map(([typed, read]) => `${typed} → ${read}`).join(", ")]);
    if (u?.alternatives.length) rows.push(["Also searched for", u.alternatives.join(" · ")]);
  }
  return rows;
}
