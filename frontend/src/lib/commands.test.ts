import { describe, expect, it } from "vitest";
import menu from "../../../shell/src/menu.rs?raw";
// Read as text, because the list itself needs a browser.
import list from "./commands.svelte.ts?raw";

const own = new Map(
  [...list.matchAll(/^ {2}(\w+): \{ title: .*?run: .*$/gm)].map((m) => [
    m[1]!,
    /shortcut: "([^"]+)"/.exec(m[0])?.[1],
  ]),
);

describe("the menu bar", () => {
  const items = [...menu.matchAll(/\("(\w+)", "[^"]*", "([^"]*)", (?:true|false)\)/g)].filter((m) => m[2]);
  it("knows the same commands and shortcuts as the interface", () => {
    expect(items.length).toBeGreaterThan(15);
    const plain = (keys: string) =>
      keys.toLowerCase().replace("cmdorctrl", "mod").replace("cmd", "mod").replace("+-", "+minus").split("+").sort().join("+");
    for (const [, id, keys] of items) {
      expect(own.has(id!), id).toBe(true);
      const shortcut = own.get(id!);
      if (shortcut) expect(plain(keys!), id).toBe(plain(shortcut));
    }
  });
  it("has every command, as the toolbar cannot be the only place", () => {
    const missing = [...own.keys()].filter((id) => !menu.includes(`"${id}"`));
    expect(missing).toEqual([]);
  });
});

describe("shortcuts", () => {
  it("are used only once, and not for what the Mac reserves", () => {
    const used = [...own.values()].filter(Boolean);
    expect(new Set(used).size).toBe(used.length);
    for (const reserved of ["mod+.", "mod+h", "mod+q", "mod+m", "mod+tab"])
      expect(used).not.toContain(reserved);
  });
});
