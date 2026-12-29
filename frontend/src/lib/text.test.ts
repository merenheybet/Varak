import { describe, expect, it } from "vitest";
import type { Line, Page } from "./api";
import { cut, piecesOf, shadesOf, spotAt, toPoints, toUnits } from "./text";

const box = (l: number, t: number, r: number, b: number): [number, number][] => [
  [l, t],
  [r, t],
  [r, b],
  [l, b],
];
const line = (id: number, text: string, top: number, words: [number, number][]) =>
  ({
    id,
    text,
    polygon: box(0.1, top, 0.9, top + 0.02),
    words: words.map(([start, end], i) => ({
      start,
      end,
      polygon: box(0.1 + i * 0.4, top, 0.45 + i * 0.4, top + 0.02),
    })),
  }) as unknown as Line;

describe("offsets", () => {
  it("counts characters outside the basic plane once", () => {
    const text = "𠮷野家 a";
    expect(toUnits(text, 1)).toBe(2);
    expect(toPoints(text, 2)).toBe(1);
    expect(cut(text, 1, 3)).toBe("野家");
  });
});

describe("shadesOf", () => {
  it("splits a word where a highlight begins, counting code points", () => {
    const mark = { id: 1, start: 1, end: 9, color: "green", note: "x", source: "user" } as const;
    const shades = shadesOf({ text: "𠮷野家", word: 0, start: 0 }, [mark]);
    expect(shades.map((s) => [s.text, s.color, s.note])).toEqual([
      ["𠮷", null, ""],
      ["野家", "green", "x"],
    ]);
    expect(shadesOf({ text: "ab", word: 0, start: 20 }, [mark])[0]!.color).toBeNull();
  });
});

describe("piecesOf", () => {
  it("can show a part of a line, for table cells", () => {
    const pieces = piecesOf(line(1, "ab cd ef", 0.1, [[0, 2], [3, 5], [6, 8]]), 3, 5);
    expect(pieces).toEqual([{ text: "cd", word: 1, start: 3 }]);
  });

  it("keeps every character", () => {
    const pieces = piecesOf(line(1, " 𠮷 b ", 0.1, [[1, 2], [3, 4]]));
    expect(pieces.map((p) => p.text).join("")).toBe(" 𠮷 b ");
    expect(pieces.filter((p) => p.word >= 0).map((p) => p.text)).toEqual(["𠮷", "b"]);
  });
});

describe("spotAt", () => {
  const page = {
    number: 3,
    lines: [
      line(1, "a b", 0.1, [[0, 1], [2, 3]]),
      line(2, "c d", 0.13, [[0, 1], [2, 3]]),
    ],
  } as unknown as Page;

  it("finds the word under the pointer", () => {
    expect(spotAt(page, 0.6, 0.11)).toEqual({ page: 3, line: 1, word: 1 });
    expect(spotAt(page, 0.2, 0.14)).toEqual({ page: 3, line: 2, word: 0 });
  });
  it("forgives a near miss, but not empty paper", () => {
    expect(spotAt(page, 0.2, 0.152)).toEqual({ page: 3, line: 2, word: 0 });
    expect(spotAt(page, 0.2, 0.5)).toBeNull();
  });
});
