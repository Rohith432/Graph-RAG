import { describe, expect, it } from "vitest";
import { type Answer, errorMessage, type Intent, type QueryResponse, type Rewrite, type Turn } from "./api";
import { fromResponse, fromTurn, mergeTurns, replyKind, retention, searchedFor, spoken, titleFrom, type TurnView, understanding, wasSearched, withoutDocument, writtenByModel } from "./conversation";
import { stageOf } from "./trace";

const answer = (p: Partial<Answer> = {}): Answer => ({ question: "q", text: "Ada leads X [1].", abstained: false, abstain_reason: null, claims: [], citations: [], conflicts: [], generator: "offline-extractive", dropped_claims: 0, ...p });
const cite = (document_id: string) => ({ n: 1, document_id, document_title: "D", chunk_id: "c", page: null, section: null, quote: "x" });
const intent = (p: Partial<Intent> = {}): Intent => ({ gate: "question", route: "lookup", needs_history: false, comparison: false, temporal: false, score: 1, margin: 1, source: "model", reason: "svm", ...p });
const rewrite = (p: Partial<Rewrite> = {}): Rewrite => ({ original: "q", standalone: "q", changed: false, method: "none", carried: [], used_facts: [], clarify: null, ...p });
const turn = (p: Partial<Turn> = {}): Turn => ({ id: "t1", conversation_id: "c", ordinal: 1, question: "q", standalone: "q", intent: intent(), focus: [], document_ids: [], answer: answer(), withheld: null, created_at: "", ...p });
const response = (p: Partial<QueryResponse> = {}) => ({ answer: answer(), retrieval: { chunks: [], paths: [] }, trace: [], usage: [], answer_cache_hit: false, total_ms: 1, ...p }) as unknown as QueryResponse;
const single = (id: string): TurnView => fromResponse("s", response(), id);

describe("turns", () => {
  it("reads the rewrite from a live reply and marks a single question", () => {
    const r = response({ turn: { conversation_id: "c", turn_id: "t9", ordinal: 1, intent: intent(), rewrite: rewrite({ standalone: "full question", changed: true }) } });
    expect(fromResponse("it?", r, "single-1")).toMatchObject({ id: "t9", question: "it?", standalone: "full question", kept: true });
    expect(single("single-1")).toMatchObject({ id: "single-1", kept: false });
  });
  it("drops everything that came from the documents of a withheld turn", () => {
    expect(fromTurn(turn({ withheld: "no_access" }), response())).toMatchObject({ answer: null, response: null });
  });
  it("keeps single questions where they were asked when stored turns are read again", () => {
    const [a, b, c] = ["a", "b", "c"].map((id) => fromTurn(turn({ id })));
    expect(mergeTurns([single("s0"), a!, single("s1"), single("s2"), b!], [a!, b!, c!]).map((t) => t.id)).toEqual(["s0", "a", "s1", "s2", "b", "c"]);
    expect(mergeTurns([a!, single("s1")], []).map((t) => t.id)).toEqual(["s1"]);
  });
  it("withholds turns that cite or list a deleted document, and no others", () => {
    const passages = { ...single("s1"), response: response({ retrieval: { chunks: [{ chunk: { document_id: "d1" } }], paths: [] } as never }) };
    const out = withoutDocument([fromTurn(turn({ answer: answer({ citations: [cite("d1")] }) })), passages, fromTurn(turn({ answer: answer({ citations: [cite("d2")] }) }))], "d1");
    expect(out.map((t) => t.withheld)).toEqual(["deleted", "deleted", null]);
    expect(out[1]!.response).toBeNull();
  });
});

describe("replies", () => {
  it.each([
    [turn({ answer: null, withheld: "deleted" }), "withheld"],
    [turn({ rewrite: rewrite({ clarify: "Which?" }) }), "clarify"],
    [turn({ intent: intent({ gate: "recall" }) }), "told"],
    [turn({ intent: intent({ gate: "small_talk" }), answer: answer({ generator: "app" }) }), "app"],
    [turn({ answer: answer({ abstained: true }) }), "abstained"],
    [turn(), "answer"],
  ])("kind %#", (t, kind) => expect(replyKind(fromTurn(t))).toBe(kind));

  it("calls only model-written answers AI-generated", () => {
    expect(["offline-extractive", "app", "openai:gpt"].map((generator) => writtenByModel(answer({ generator })))).toEqual([false, false, true]);
    expect(writtenByModel(answer({ generator: "openai:gpt", abstained: true }))).toBe(false);
  });
  it("shows the searched question only when it was rewritten and searched", () => {
    expect(searchedFor(fromTurn(turn({ question: " q " })))).toBeNull();
    expect(searchedFor(fromTurn(turn({ standalone: "full" })))).toBe("full");
    expect(searchedFor(fromTurn(turn({ standalone: "full", intent: intent({ gate: "forget" }) })))).toBeNull();
    expect(searchedFor(fromTurn(turn({ standalone: "full", rewrite: rewrite({ clarify: "Which?" }) })))).toBeNull();
  });
  it("does not claim a search for a question back that was read from the server", () => {
    const t = fromTurn(turn({ standalone: "full", answer: answer({ generator: "app", text: "Do you mean X or Y?" }) }));
    expect([wasSearched(t), replyKind(t), searchedFor(t)]).toEqual([false, "app", null]);
  });
  it("speaks the reply without citation markers", () => {
    expect(spoken(fromTurn(turn({ answer: answer({ text: "A [1][2]. B [1, 2].", citations: [cite("d")] }) })))).toBe("A. B. 1 source.");
    expect(spoken(fromTurn(turn({ rewrite: rewrite({ clarify: "Which?", options: ["X", "Y"] }) })))).toBe("Which? X Y");
    expect(spoken(fromTurn(turn({ answer: null, withheld: "deleted" })))).toContain("deleted");
  });
});

describe("understanding", () => {
  const rows = (t: TurnView) => Object.fromEntries(understanding(t));
  it("shows how a misspelled question was read", () => {
    const u = { original: "suger", question: "sugar?", corrections: [["suger", "sugar"]] as [string, string][], alternatives: ["cane?"], method: "rules" as const };
    const t = fromResponse("suger", response({ intent: intent(), understanding: u }), "single-1");
    expect(searchedFor(t)).toBe("sugar?");
    expect(rows(t)).toMatchObject({ "Searched for": "sugar?", "Spelling read as": "suger → sugar", "Also searched for": "cane?" });
  });
  it("lists gate, route, flags, source and rewrite steps", () => {
    const r = rewrite({ standalone: "full", changed: true, method: "focus", carried: ["Ada"], used_facts: ["f"] });
    expect(rows(fromTurn(turn({ standalone: "full", intent: intent({ route: "multi_hop", needs_history: true, temporal: true }), rewrite: r })))).toMatchObject({
      "Looking for": "Several connected facts",
      "Also noticed": "Depends on earlier questions, asks about time",
      "Decided by": "The local classifier (svm)",
      "Names carried over": "Ada",
      "Searched for": "full",
    });
  });
  it("leaves out search details when nothing was searched", () => {
    expect(rows(fromTurn(turn({ intent: intent({ gate: "small_talk" }) })))).not.toHaveProperty("Looking for");
    expect(rows(fromTurn(turn({ rewrite: rewrite({ clarify: "Which?" }) })))).toHaveProperty("Not searched");
  });
  it("puts the new steps under the question", () => expect(["intent", "rewrite"].map(stageOf)).toEqual(["question", "question"]));
});

it("names a conversation after its first question", () => {
  expect(titleFrom("  Who\n runs  X? ")).toBe("Who runs X?");
  expect(titleFrom("word ".repeat(30))).toBe(`${"word ".repeat(12).trim()}…`);
  expect(titleFrom("x".repeat(80))).toBe(`${"x".repeat(60)}…`);
});
it("states how long conversations are kept", () => {
  expect(retention({ conversation_days: 30 })).toContain("30 days");
  expect(retention({ conversation_days: 0 })).toContain("until you delete");
  expect(retention({})).toBe("Conversations are kept on this computer.");
});
it("reads problem+json", () => {
  expect(errorMessage({ type: "about:blank", title: "Not Found", status: 404, detail: "This conversation no longer exists." }, 404)).toBe("This conversation no longer exists.");
  expect(errorMessage({ title: "Not Found", status: 404 }, 404)).toBe("Not Found.");
});
