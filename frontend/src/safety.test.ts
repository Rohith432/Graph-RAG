import { expect, it } from "vitest";
import { GROUP_COLOURS, lookOf } from "./types";

const sources = import.meta.glob<string>(["./**/*.{ts,tsx}", "!./**/*.test.ts"], { query: "?raw", import: "default", eager: true });

it("renders document text as text only", () => {
  expect(Object.keys(sources).length).toBeGreaterThan(10);
  for (const [file, code] of Object.entries(sources)) {
    expect(code, file).not.toMatch(/dangerouslySetInnerHTML|innerHTML|insertAdjacentHTML|document\.write|<img\b|<iframe\b/);
    expect(code, file).not.toMatch(/https?:\/\//);
  }
});

it("gives every entity type its own colour and outline", () => {
  const looks = ["PERSON", "ORGANIZATION", "LOCATION", "PRODUCT", "TECHNOLOGY", "PROJECT", "EVENT", "WORK", "CONCEPT"].map(lookOf);
  for (const pick of [(l: (typeof looks)[number]) => l.light, (l: (typeof looks)[number]) => l.dark, (l: (typeof looks)[number]) => String(l.points)])
    expect(new Set(looks.map(pick)).size).toBe(looks.length);
  expect(GROUP_COLOURS.light.length).toBe(GROUP_COLOURS.dark.length);
});
