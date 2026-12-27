import { describe, expect, it } from "vitest";
import { blocks, pieces } from "./rich";

describe("answers", () => {
  it("splits paragraphs and lists", () => {
    const found = blocks("One\ntwo\n\n- a\n  - b\n\n1. c");
    expect(found.map((b) => b.kind)).toEqual(["text", "list", "list"]);
    const list = found[1]!;
    expect(list.kind === "list" && list.items.map((i) => i.level)).toEqual([0, 1]);
  });

  it("marks bold text and pages", () => {
    expect(pieces("**Anna** (page 12)")).toEqual([
      { text: "Anna", bold: true },
      { text: " (", bold: false },
      { text: "page 12", bold: false, page: 12 },
      { text: ")", bold: false },
    ]);
  });

  it("copes with half-written answers and never makes HTML", () => {
    expect(pieces("**An").map((p) => p.text).join("")).toBe("An");
    expect(pieces("<b>x</b>")).toEqual([{ text: "<b>x</b>", bold: false }]);
  });
});
