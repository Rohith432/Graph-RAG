import { describe, expect, it } from "vitest";
import { errorMessage, type Claim, type GraphPath, type QueryResponse, type TraceStep } from "./api";
import { parseRoute } from "./route";
import { tokenFromHash } from "./session";
import { findQuote, hopForward, place, predicate, segmentAnswer, splitCitations } from "./text";
import { allSteps, detailPairs, pipeline, stageOf } from "./trace";

const known = new Set([1, 2, 3]);
const step = (stage: string, ms = 1, cache_hit: boolean | null = null): TraceStep => ({ stage, ms, cache_hit, detail: {} });

describe("splitCitations", () => {
  it("separates adjacent and comma-joined markers", () => {
    expect(splitCitations("A [1][2] b [1, 3].", known)).toEqual([
      { type: "text", text: "A " },
      { type: "cite", n: 1 },
      { type: "cite", n: 2 },
      { type: "text", text: " b " },
      { type: "cite", n: 1 },
      { type: "cite", n: 3 },
      { type: "text", text: "." },
    ]);
  });
  it("leaves markers without a citation as text", () => {
    expect(splitCitations("see [9] and [x] [1,9]", known)).toEqual([{ type: "text", text: "see [9] and [x] [1,9]" }]);
  });
  it("keeps markup as literal text", () => {
    expect(splitCitations("<img src=x> [1]", known)[0]).toEqual({ type: "text", text: "<img src=x> " });
  });
  it("handles empty text", () => expect(splitCitations("", known)).toEqual([]));
});

describe("segmentAnswer", () => {
  const claim = (text: string, kind: Claim["kind"]): Claim => ({ text, kind, citations: [1] });
  it("places claims in order and keeps every character", () => {
    const text = "Intro. Ada leads X. [1] So Ada uses Y. [2]";
    const { segments, unplaced } = segmentAnswer(text, [claim("So Ada uses Y.", "inferred"), claim("Ada leads X.", "explicit")]);
    expect(segments.map((s) => s.text).join("")).toBe(text);
    expect(segments.filter((s) => s.kind).map((s) => s.kind)).toEqual(["explicit", "inferred"]);
    expect(unplaced).toEqual([]);
  });
  it("gives repeated claims different places and reports missing ones", () => {
    const { segments, unplaced } = segmentAnswer("Yes. Yes.", [claim("Yes.", "explicit"), claim("Yes.", "inferred"), claim("No.", "explicit")]);
    expect(segments.map((s) => s.kind)).toEqual(["explicit", null, "inferred"]);
    expect(unplaced.map((c) => c.text)).toEqual(["No."]);
  });
});

describe("findQuote", () => {
  it("finds an exact quote", () => expect(findQuote("one two three", "two")).toEqual([4, 7]));
  it("ignores white space differences", () => expect(findQuote("one\n  two three", "one two")).toEqual([0, 9]));
  it("treats pattern characters literally", () => expect(findQuote("cost (a+b)?\n$5", "(a+b)? $5")).toEqual([5, 14]));
  it("returns null when absent or empty", () => {
    expect(findQuote("abc", "abd")).toBeNull();
    expect(findQuote("abc", "  ")).toBeNull();
  });
});

describe("labels", () => {
  it("describes a place", () => {
    expect(place({ page: 2, page_end: 3, section: "Scope" })).toBe("pages 2 to 3, section “Scope”");
    expect(place({ page: null, section: null })).toBe("");
  });
  it("uses the document's verb for OTHER and marks negatives", () => {
    expect(predicate({ relation: "HAS_CEO", raw_predicate: "x", polarity: "positive" })).toBe("has CEO");
    expect(predicate({ relation: "OTHER", raw_predicate: "audits", polarity: "negative" })).toBe("audits (stated as not true)");
  });
  it("knows when a hop is walked against its direction", () => {
    const p = { entity_ids: ["a", "b", "c"], assertions: [{ subject_id: "a" }, { subject_id: "c" }] } as GraphPath;
    expect([hopForward(p, 0), hopForward(p, 1)]).toEqual([true, false]);
  });
});

describe("trace mapping", () => {
  it.each([
    ["router", "question"],
    ["entity_linking", "entities"],
    ["graph_ppr", "retrieval"],
    ["bm25", "retrieval"],
    ["query_embedding", "retrieval"],
    ["graph_paths", "structure"],
    ["community_search", "structure"],
    ["fusion", "evidence"],
    ["context", "context"],
    ["generation", "generation"],
    ["citation_validation", "citations"],
    ["mystery", "other"],
  ])("%s -> %s", (name, id) => expect(stageOf(name)).toBe(id));

  it("sums time, combines cache state and keeps unknown steps", () => {
    const rows = pipeline([step("bm25", 2, true), step("dense", 3, false), step("mystery", 4)]);
    expect(rows.find((r) => r.id === "retrieval")).toMatchObject({ ms: 5, cache: "partial" });
    expect(rows.find((r) => r.id === "generation")).toMatchObject({ ms: null, cache: null });
    expect(rows.at(-1)).toMatchObject({ id: "other", ms: 4 });
  });
  it("does not repeat retrieval steps", () => {
    const r = { trace: [step("bm25"), step("generate")], retrieval: { trace: [step("bm25"), step("link")] } } as QueryResponse;
    expect(allSteps(r).map((s) => s.stage)).toEqual(["link", "bm25", "generate"]);
  });
  it("summarises detail", () => {
    expect(detailPairs({ a: 0.12345, b: [1, 2], c: null, d: [{}], e: { x: 1 } })).toEqual([
      ["a", "0.123"],
      ["b", "1, 2"],
      ["d", "1 item"],
      ["e", "x 1"],
    ]);
  });
});

describe("session, routes and errors", () => {
  it("reads a token only from a token fragment", () => {
    expect(tokenFromHash("#token=ab%2Bc")).toBe("ab+c");
    expect(tokenFromHash("#token=a+c/d=")).toBe("a+c/d=");
    expect(tokenFromHash("#/ask?token=x")).toBeNull();
    expect(tokenFromHash("#token=")).toBeNull();
  });
  it("parses routes and falls back to ask", () => {
    expect(parseRoute("#/inspect/cache")).toMatchObject({ view: "inspect", sub: "cache" });
    expect(parseRoute("#/graph?entity=e%201").params.get("entity")).toBe("e 1");
    expect(parseRoute("#/nope").view).toBe("ask");
    expect(parseRoute("").view).toBe("ask");
  });
  it("reads both error shapes", () => {
    expect(errorMessage({ detail: "Too large" }, 413)).toBe("Too large");
    expect(errorMessage({ detail: [{ msg: "Field required" }] }, 422)).toBe("Field required");
    expect(errorMessage(null, 500)).toContain("500");
  });
});
