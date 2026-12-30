// Every command of the app in one place. The toolbar, the menus, the keyboard and the menu
// bar of the desktop window all use this list, so they cannot differ.
import { editor } from "./editor.svelte";

export interface Item {
  title: string;
  run: () => void;
  /** As shown in menus. */
  keys?: string;
  enabled?: boolean;
  danger?: boolean;
}

const mac = /Mac|iPhone|iPad/.test(navigator.platform);

/** "shift+mod+e" as the platform writes it. */
export function keysOf(shortcut: string): string {
  const parts = shortcut.split("+");
  const key = parts.pop()!;
  const shown = { enter: mac ? "↩" : "Enter", plus: "+", minus: "−" }[key] ?? key.toUpperCase();
  if (!mac) return [...parts.map((p) => ({ mod: "Ctrl", shift: "Shift" })[p] ?? p), shown].join("+");
  // Always in this order: Control, Option, Shift, Command.
  const order = ["ctrl", "alt", "shift", "mod"];
  const signs: Record<string, string> = { ctrl: "⌃", alt: "⌥", shift: "⇧", mod: "⌘" };
  return order.filter((p) => parts.includes(p)).map((p) => signs[p]).join("") + shown;
}

interface Command {
  title: () => string;
  run: () => void;
  shortcut?: string;
  /** Needs an open document that is not being prepared. */
  document?: boolean;
  /** Also works while typing in a field. */
  typing?: boolean;
}

/** In a field with something typed, this means the typing. Otherwise the last change. */
function undoOrRedo(back: boolean): void {
  const field = document.activeElement;
  // After Return, the next line is open already, but nothing has been typed there yet.
  const untouched = field instanceof HTMLTextAreaElement && field.dataset.edits && !editor.isDraft(Number(field.dataset.edits), field.value);
  if (field?.matches("input, textarea") && !untouched) document.execCommand(back ? "undo" : "redo");
  else void editor.step(back);
}

const panel = (name: "find" | "highlights" | "chat") => () => editor.togglePanel(name);

export const commands = {
  open: { title: () => "Open…", run: () => (editor.sheet = "open"), shortcut: "mod+o", typing: true },
  library: { title: () => "Show All Files", run: () => editor.home(), shortcut: "shift+mod+o", typing: true },
  export: { title: () => "Export…", run: () => (editor.sheet = "export"), shortcut: "shift+mod+e", document: true, typing: true },
  close: { title: () => "Close Document", run: () => editor.id && editor.close(editor.id), document: true },
  settings: { title: () => "Settings…", run: () => (editor.sheet = "settings"), shortcut: "mod+,", typing: true },
  undo: { title: () => "Undo", run: () => undoOrRedo(true), shortcut: "mod+z", document: true },
  redo: { title: () => "Redo", run: () => undoOrRedo(false), shortcut: "shift+mod+z", document: true },
  find: { title: () => "Find and Replace…", run: () => editor.openPanel("find"), shortcut: "mod+f", document: true, typing: true },
  next: { title: () => "Next Marked Word", run: () => editor.check(), shortcut: "mod+;", document: true, typing: true },
  previous: { title: () => "Previous Marked Word", run: () => editor.check(true), shortcut: "shift+mod+;", document: true, typing: true },
  settle: { title: () => "Confirm Marked Word", run: () => editor.checking && void editor.settle(), shortcut: "mod+enter", document: true },
  sidebar: { title: () => (editor.sidebar ? "Hide Page Strip" : "Show Page Strip"), run: () => editor.setSidebar(!editor.sidebar), shortcut: "ctrl+mod+s", document: true, typing: true },
  highlights: { title: () => (editor.panel === "highlights" ? "Hide Highlights" : "Show Highlights"), run: panel("highlights"), shortcut: "shift+mod+h", document: true, typing: true },
  chat: { title: () => (editor.panel === "chat" ? "Hide Chat" : "Show Chat"), run: panel("chat"), shortcut: "shift+mod+k", document: true, typing: true },
  lines: { title: () => "Text as Lines", run: () => editor.setView("lines"), shortcut: "mod+1", document: true, typing: true },
  full: { title: () => "Full Text", run: () => editor.setView("full"), shortcut: "mod+2", document: true, typing: true },
  both: { title: () => "Scan and Text", run: () => editor.setPanes("both"), shortcut: "mod+3", document: true, typing: true },
  scan: { title: () => "Scan Only", run: () => editor.setPanes("scan"), shortcut: "mod+4", document: true, typing: true },
  text: { title: () => "Text Only", run: () => editor.setPanes("text"), shortcut: "mod+5", document: true, typing: true },
  larger: { title: () => "Larger Text", run: () => editor.setScale(editor.scale * 1.1), shortcut: "mod+plus", document: true, typing: true },
  smaller: { title: () => "Smaller Text", run: () => editor.setScale(editor.scale / 1.1), shortcut: "mod+minus", document: true, typing: true },
  normal: { title: () => "Actual Text Size", run: () => editor.setScale(1), shortcut: "mod+0", document: true, typing: true },
  zoomIn: { title: () => "Zoom In on Scan", run: () => editor.setZoom(editor.zoom * 1.25), shortcut: "alt+mod+plus", document: true, typing: true },
  zoomOut: { title: () => "Zoom Out of Scan", run: () => editor.setZoom(editor.zoom / 1.25), shortcut: "alt+mod+minus", document: true, typing: true },
  zoomFit: { title: () => "Fit Scan to Width", run: () => editor.setZoom(1), shortcut: "alt+mod+0", document: true, typing: true },
  pictures: { title: () => (editor.pictures ? "Show Page Numbers Only" : "Show Page Pictures"), run: () => editor.setPictures(!editor.pictures), document: true },
  readFailed: { title: () => "Read Failed Pages Again", run: () => void editor.readFailed(), document: true },
  gentle: { title: () => (editor.gentle ? "Read at Full Speed" : "Read Gently"), run: () => void editor.setGentle(!editor.gentle) },
  pause: { title: () => (editor.paused ? "Resume Reading" : "Pause Reading"), run: () => void editor.setPaused(!editor.paused) },
} satisfies Record<string, Command>;

export type CommandName = keyof typeof commands;

const ready = () => !!editor.doc && !editor.doc.prepare;

export function item(name: CommandName): Item {
  const command: Command = commands[name];
  return {
    title: command.title(),
    run: command.run,
    keys: command.shortcut && keysOf(command.shortcut),
    enabled: !command.document || ready(),
  };
}

/** Where each command is in a menu bar. null draws a line. */
export const bar: [string, (CommandName | null)[]][] = [
  ["File", ["open", "library", null, "close", "export"]],
  ["Edit", ["undo", "redo", null, "find"]],
  ["View", ["both", "scan", "text", null, "lines", "full", null, "zoomIn", "zoomOut", "zoomFit", null, "larger", "smaller", "normal", null, "sidebar", "pictures", null, "highlights", "chat"]],
  ["Document", ["next", "previous", "settle", null, "pause", "gentle", "readFailed"]],
  ["App", ["settings"]],
];

/** The menu bar as data, for the window around the app. */
export const menus = () =>
  bar.map(([title, names]) => ({
    title,
    items: names.map((name) => name && { id: name, title: item(name).title, keys: (commands[name] as Command).shortcut ?? "", enabled: item(name).enabled }),
  }));

/** What a button tells when pointing at it. */
export const tip = (name: CommandName): string => {
  const { title, keys } = item(name);
  return keys ? `${title} (${keys})` : title;
};

export function run(name: string): void {
  if (name in commands && item(name as CommandName).enabled && !editor.busyWithSheet)
    commands[name as CommandName].run();
}

/** Runs the command that belongs to the pressed keys. */
export function press(event: KeyboardEvent): void {
  // The menu bar of a desktop window has the same shortcuts and would run them again.
  if ((window as { OCRLLM?: { menu?: unknown } }).OCRLLM?.menu) return;
  if (!(event.metaKey || event.ctrlKey) || editor.busyWithSheet) return;
  const typing = event.target instanceof Element && event.target.matches("input, textarea, select");
  const names: Record<string, string> = { "=": "plus", "+": "plus", "-": "minus", ":": ";", _: "minus" };
  const pressed = names[event.key] ?? event.key.toLowerCase();
  for (const [name, command] of Object.entries(commands) as [string, Command][]) {
    if (!command.shortcut || (typing && !command.typing)) continue;
    const parts = command.shortcut.split("+");
    const key = parts.pop();
    const mod = mac ? event.metaKey : event.ctrlKey;
    if (key !== pressed || mod !== parts.includes("mod")) continue;
    // Plus needs Shift on many keyboards.
    if (key !== "plus" && event.shiftKey !== parts.includes("shift")) continue;
    if (mac && event.ctrlKey !== parts.includes("ctrl")) continue;
    if (event.altKey !== parts.includes("alt")) continue;
    event.preventDefault();
    return run(name);
  }
}
