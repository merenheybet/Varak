import { describe, expect, it } from "vitest";
// Read as text, because the list itself needs a browser.
import list from "./commands.svelte.ts?raw";

const own = new Map(
  [...list.matchAll(/^ {2}(\w+): \{ title: .*?run: .*$/gm)].map((m) => [
    m[1]!,
    /shortcut: "([^"]+)"/.exec(m[0])?.[1],
  ]),
);
const bar = list.slice(list.indexOf("export const bar"), list.indexOf("export const menus"));

describe("commands", () => {
  it("are all in the menu bar, as a button cannot be the only way", () => {
    expect(own.size).toBeGreaterThan(25);
    expect([...own.keys()].filter((id) => !bar.includes(`"${id}"`))).toEqual([]);
  });

  it("use every shortcut only once, and none that the Mac reserves", () => {
    const used = [...own.values()].filter(Boolean);
    expect(new Set(used).size).toBe(used.length);
    for (const reserved of ["mod+.", "mod+h", "mod+q", "mod+m", "mod+tab"])
      expect(used).not.toContain(reserved);
  });
});
