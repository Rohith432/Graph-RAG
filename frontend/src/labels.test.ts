import { describe, expect, it } from "vitest";
import { labelsThatFit } from "./labels";
import { linkedOnly } from "./text";

describe("labelsThatFit", () => {
  const at = (id: string, x: number, y: number, rank: number) => ({ id, text: "Ten letter", x, y, rank });
  it("prefers the best connected where two would overlap", () => {
    expect([...labelsThatFit([at("a", 0, 0, 1), at("b", 20, 5, 9), at("c", 20, 60, 0), at("d", 300, 0, 0)])].sort()).toEqual(["b", "c", "d"]);
  });
  it("always names the chosen entity", () => {
    expect(labelsThatFit([at("a", 0, 0, 1), at("b", 20, 5, 9)], "a")).toEqual(new Set(["a"]));
  });
});

describe("linkedOnly", () => {
  const nodes = [{ id: "a" }, { id: "b" }, { id: "c" }];
  it("keeps entities with a visible relationship and the chosen one", () => {
    expect(linkedOnly(nodes, [{ source: "a", target: "b" }], null)).toEqual([{ id: "a" }, { id: "b" }]);
    expect(linkedOnly(nodes, [{ source: "a", target: "b" }], "c")).toHaveLength(3);
  });
});
