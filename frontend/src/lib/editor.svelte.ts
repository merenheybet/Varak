// What is open and what the user is pointing at. Views read this, api.ts fills it.
import { SvelteMap } from "svelte/reactivity";
import {
  api,
  ApiError,
  listen,
  type Anchor,
  type Doc,
  type Doubt,
  type Color,
  type Highlight,
  type Helper,
  type Kind,
  type Language,
  type Line,
  type Message,
  type Page,
  type Place,
  type ServerEvent,
  type Settings,
} from "./api";
import {
  cut,
  followWord,
  onlyChange,
  placesOf,
  splitLike,
  trimBoth,
  wordsOf,
  type Spot,
} from "./text";

function saved(key: string, fallback: string): string {
  try {
    return localStorage.getItem(key) ?? fallback;
  } catch {
    return fallback;
  }
}

function save(key: string, value: string): void {
  try {
    localStorage.setItem(key, value);
  } catch {
    // Only a convenience, so it may fail.
  }
}

class Editor {
  docs = $state.raw<Doc[]>([]);
  /** The open documents, in the order of their tabs. */
  tabs = $state.raw<string[]>([]);
  /** The document in view. Null shows the library. */
  id = $state<string | null>(null);
  doc = $derived(this.docs.find((d) => d.id === this.id) ?? null);
  pages = new SvelteMap<number, Page>();
  messages = $state.raw<Message[]>([]);
  /** The page the user is looking at. */
  page = $state(1);
  /** The word under the pointer, on either side. */
  hover = $state.raw<Spot | null>(null);
  /** The place that one side asks the other side to show. */
  target = $state.raw<{ spot: Spot; in: "scan" | "text" | "both" } | null>(null);
  view = $state<"lines" | "full">(saved("view", "lines") === "full" ? "full" : "lines");
  panel = $state<"chat" | "find" | "highlights" | null>(null);
  /** The sheet in front of the window. */
  sheet = $state<"open" | "export" | "settings" | null>(null);
  /** A question that has to be answered before something is lost. */
  alert = $state.raw<{
    title: string;
    text: string;
    action: string;
    danger?: boolean;
    run: () => void;
  } | null>(null);
  sidebar = $state(saved("sidebar", "shown") !== "hidden");
  /** Whether the window has no room for the sidebar. */
  narrow = $state(false);
  panes = $state<"both" | "scan" | "text">(
    (["scan", "text"] as const).find((x) => x === saved("panes", "both")) ?? "both",
  );
  /** All highlights of the document, while their panel is open. */
  highlights = $state.raw<Highlight[]>([]);
  /** The new highlight that a note is wanted for. */
  noting = $state<number | null>(null);
  autoApply = $state(saved("auto-apply", "no") === "yes");
  /** How many doubtful words are marked: 0 none, 1 few, 2 more, 3 many. */
  marks = $state(Number(saved("marks", "1")) || 0);
  /** The marked words of the document, in reading order. */
  doubts = $state.raw<Doubt[]>([]);
  /** The marked word that is being checked. */
  checking = $state.raw<Doubt | null>(null);
  /** What the checked word is being changed to. alone: nothing else in the line changed. */
  fix = $state.raw<{ text: string; alone: boolean; saved: boolean } | null>(null);
  /** Grows when a line that is being changed should close without saving. */
  dropped = $state(0);
  /** How often the checked word occurs in the document. */
  same = $state(0);
  /** The text that is selected, which a question in the chat is about. */
  selection = $state.raw<Anchor | null>(null);
  /** Size of the scan, where 1 fits the width of its pane. */
  zoom = $state(1);
  /** Size of the text, where 1 is normal. */
  scale = $state(Math.min(3, Math.max(0.6, Number(saved("scale", "1")) || 1)));
  /** The answer that is being written right now. */
  writing = $state.raw<{ message: number; text: string } | null>(null);
  /** Who answers in the chat. */
  helper = $state<Helper>("local");
  settings = $state.raw<Settings | null>(null);
  paused = $state(false);
  /** Whether reading rests after each page. */
  gentle = $state(false);
  connected = $state(true);
  notice = $state<string | null>(null);
  /** Something the notice offers to do. */
  offer = $state.raw<{ title: string; run: () => void } | null>(null);

  #loading = new Map<number, Promise<void>>();
  /** The page that was last in view, for each document. */
  #places = new Map<string, number>();
  #noticeTimer = 0;
  #doubtTimer = 0;
  #highlightTimer = 0;
  /** Where in the list the last checked word was. */
  #at = 0;
  /** The latest change of a line, until the backend has it. */
  #saving: Promise<unknown> = Promise.resolve();

  start(): () => void {
    void this.refresh(true);
    void this.loadSettings();
    // On the Neural Engine, the chat model can be ready all the time.
    void api
      .assistant()
      .then(async (state) => {
        if (state.always_on) await api.prepare();
      })
      .catch(() => {});
    return listen(
      (event) => void this.#on(event),
      (connected) => {
        // Anything may have happened while the connection was down.
        if (connected && !this.connected) void this.refresh();
        this.connected = connected;
      },
    );
  }

  /** Whether something in front has to be closed first. */
  get busyWithSheet(): boolean {
    return !!this.sheet || !!this.alert;
  }

  setSidebar(shown: boolean): void {
    this.sidebar = shown;
    save("sidebar", shown ? "shown" : "hidden");
  }

  /** Whether the pages list shows pictures. */
  pictures = $state(saved("pictures", "yes") === "yes");

  setPictures(shown: boolean): void {
    this.pictures = shown;
    save("pictures", shown ? "yes" : "no");
  }

  setPanes(panes: "both" | "scan" | "text"): void {
    this.panes = panes;
    save("panes", panes);
  }

  openPanel(panel: "chat" | "find" | "highlights"): void {
    this.panel = panel;
    void this.loadHighlights();
  }

  togglePanel(panel: "chat" | "find" | "highlights"): void {
    if (this.panel === panel) this.panel = null;
    else this.openPanel(panel);
  }

  setView(view: "lines" | "full"): void {
    this.view = view;
    save("view", view);
  }

  setAutoApply(on: boolean): void {
    this.autoApply = on;
    save("auto-apply", on ? "yes" : "no");
  }

  setMarks(marks: number): void {
    this.marks = marks;
    save("marks", String(marks));
    this.checking = null;
    this.fix = null;
    void this.#loadDoubts();
  }

  /** Whether a word is marked at the chosen setting. */
  marked(doubt: number): boolean {
    return this.marks > 0 && doubt >= 4 - this.marks;
  }

  async #loadDoubts(): Promise<void> {
    const [id, marks] = [this.id, this.marks];
    if (!id || !marks) {
      this.doubts = [];
      return;
    }
    const doubts = await this.try(() => api.doubts(id, 4 - marks));
    if (doubts && this.id === id && this.marks === marks) this.doubts = doubts;
  }

  /** While pages are being read, many events come at once. */
  #doubtsChanged(): void {
    clearTimeout(this.#doubtTimer);
    this.#doubtTimer = window.setTimeout(() => void this.#loadDoubts(), 300);
  }

  /** Goes to the next marked word, or to the one before. */
  check(back = false): void {
    if (!this.doubts.length) return;
    const now = this.checking;
    const at = now
      ? this.doubts.findIndex((d) => d.line === now.line && d.word === now.word)
      : -1;
    let next: number;
    if (at >= 0) next = at + (back ? -1 : 1);
    // The word has been corrected or confirmed, so the next one took its place.
    else if (now) next = this.#at - (back ? 1 : 0);
    else {
      // Start with the page in view.
      const later = this.doubts.findIndex((d) => d.page >= this.page);
      next = later < 0 ? 0 : later - (back ? 1 : 0);
    }
    this.#at = (next + this.doubts.length) % this.doubts.length;
    this.checking = this.doubts[this.#at]!;
    this.fix = null;
    void this.#countSame(this.checking);
    this.showChecked();
  }

  showChecked(): void {
    const doubt = this.checking;
    if (!doubt) return;
    this.look(doubt.page);
    this.show({ page: doubt.page, line: doubt.line, word: doubt.word }, "both");
  }

  /** Looks how often the checked word occurs, for correcting all of them at once. */
  async #countSame(doubt: Doubt): Promise<void> {
    this.same = 0;
    const id = this.id;
    const [word] = trimBoth(doubt.text, doubt.text);
    if (!id || !word) return;
    const found = await api.search(id, word).catch(() => []);
    if (this.checking === doubt) this.same = found.filter((m) => m.exact).length;
  }

  /** Follows the checked word while its line is being changed. */
  drafted(line: Line, text: string, saved = false): void {
    const doubt = this.checking;
    if (!doubt || doubt.line !== line.id) return;
    const now = followWord(wordsOf(line), splitLike(line, text), doubt.word);
    if ("fix" in now) this.fix = { text: now.fix, alone: now.alone, saved };
    else {
      this.fix = null;
      if (saved) this.checking = { ...doubt, word: now.index };
    }
  }

  /** The user types a correction next to the question. */
  typeFix(text: string): void {
    const doubt = this.checking;
    if (!doubt) return;
    this.fix = text === doubt.text ? null : { text, alone: true, saved: false };
  }

  /** The main button: the word is right, or its correction gets saved. Then the next one. */
  async settle(): Promise<void> {
    // Clicking the button ends the editing of a line, which saves it first.
    await this.#saving;
    if (!this.checking) return;
    if (!this.fix) return this.#confirm();
    if (!this.fix.saved && !(await this.#saveFix())) return;
    await this.#next();
  }

  /** Makes the same correction wherever this word occurs, as one step. */
  async fixAll(): Promise<void> {
    await this.#saving;
    const [id, doubt, fix] = [this.id, this.checking, this.fix];
    if (!id || !doubt || !fix?.alone) return;
    const [from, to] = trimBoth(doubt.text, fix.text.trim());
    const found = await this.try(() => api.search(id, from));
    if (!found) return;
    const exact = found.filter((match) => match.exact);
    const unread = this.doc?.pages.some((p) => p.status === "queued" || p.status === "running");
    // The open line is changed together with the others, so that one undo is enough.
    this.dropped++;
    if (exact.length) {
      if (!(await this.replace(to, placesOf(exact), unread ? from : null))) return;
      const places = exact.length === 1 ? "1 place" : `${exact.length} places`;
      const later = unread ? ", and it will be changed on pages read later" : "";
      this.say(`“${from}” is now “${to}” in ${places}${later}. Undo takes it back.`);
    } else this.say(`“${from}” does not occur anywhere else`);
    await this.#next();
  }

  async #saveFix(): Promise<boolean> {
    const [doubt, fix] = [this.checking!, this.fix!];
    await this.load(doubt.page);
    const line = this.pages.get(doubt.page)?.lines.find((l) => l.id === doubt.line);
    const word = line?.words[doubt.word];
    if (!line || !word || cut(line.text, word.start, word.end) !== doubt.text) {
      this.say("The text has changed in the meantime");
      this.checking = null;
      return false;
    }
    const text =
      cut(line.text, 0, word.start) + fix.text.trim() + cut(line.text, word.end, Infinity);
    return this.edit(line, text);
  }

  /** Goes on once the list no longer has the words that were just settled. */
  async #next(): Promise<void> {
    clearTimeout(this.#doubtTimer);
    await this.#loadDoubts();
    this.fix = null;
    if (this.doubts.length) this.check();
    else {
      this.checking = null;
      this.say("No marked words are left");
    }
  }

  async #confirm(): Promise<void> {
    const doubt = this.checking!;
    const page = await this.try(() => api.confirm(doubt));
    if (page && this.pages.has(page.number)) this.pages.set(page.number, page);
    await this.#next();
  }

  say(text: string, offer: { title: string; run: () => void } | null = null): void {
    this.notice = text;
    this.offer = offer;
    clearTimeout(this.#noticeTimer);
    // An offer takes longer to read and to decide on.
    this.#noticeTimer = window.setTimeout(() => (this.notice = null), offer ? 12_000 : 5000);
  }

  /** After a word was corrected by hand, offers the same for its other occurrences. */
  async #offerOthers(line: Line, text: string): Promise<void> {
    const id = this.id;
    const change = onlyChange(wordsOf(line), splitLike(line, text));
    // While checking marked words, there is a button for this.
    if (!id || !change || this.checking) return;
    const [from, to] = change;
    const found = await api.search(id, from).catch(() => []);
    const exact = found.filter((match) => match.exact);
    if (!exact.length || this.id !== id) return;
    const places = exact.length === 1 ? "1 more place" : `${exact.length} more places`;
    this.say(`“${from}” is in ${places}`, {
      title: `Change to “${to}”`,
      run: () =>
        void (async () => {
          const doc = this.docs.find((d) => d.id === id);
          const unread = doc?.pages.some((p) => p.status === "queued" || p.status === "running");
          if (this.id === id && (await this.replace(to, placesOf(exact), unread ? from : null)))
            this.say(`Changed ${places}. Undo takes it back.`);
        })(),
    });
  }

  /** Runs work and shows a message if it fails. */
  async try<T>(work: () => Promise<T>): Promise<T | undefined> {
    try {
      return await work();
    } catch (problem) {
      this.say(problem instanceof ApiError ? problem.message : "The backend is not reachable");
      return undefined;
    }
  }

  async refresh(first = false): Promise<void> {
    await this.try(async () => {
      this.docs = await api.documents();
      const queue = await api.queue();
      this.paused = queue.paused;
      this.gentle = !!queue.gentle;
    });
    if (first) {
      const known = new Set(this.docs.map((d) => d.id));
      this.tabs = saved("tabs", "").split(",").filter((id) => known.has(id));
      const last = saved("document", "");
      if (known.has(last)) this.open(last);
    } else if (this.id) {
      this.#reloadPages();
      void this.#loadMessages();
      void this.#loadDoubts();
    }
  }

  async loadSettings(): Promise<void> {
    this.settings = (await this.try(() => api.settings())) ?? this.settings;
  }

  /** Whether a helper outside this computer has been set up. */
  has(helper: Helper): boolean {
    return helper === "local" || !!this.settings?.[helper].ready;
  }

  /** Who a helper is, in words. */
  nameOf(helper: Helper): string {
    if (helper === "local") return "This computer";
    const kind = helper === "cloud" ? "Cloud" : "Your server";
    try {
      return `${kind} (${new URL(this.settings![helper].url).hostname})`;
    } catch {
      return kind;
    }
  }

  /** Shows the library, with all tabs still open. */
  home(): void {
    this.id = null;
    save("document", "");
  }

  close(id: string): void {
    const at = this.tabs.indexOf(id);
    this.tabs = this.tabs.filter((other) => other !== id);
    save("tabs", this.tabs.join(","));
    this.#places.delete(id);
    if (this.id !== id) return;
    const next = this.tabs[at] ?? this.tabs[at - 1];
    if (next) this.open(next);
    else this.home();
  }

  open(id: string): void {
    if (!this.tabs.includes(id)) {
      this.tabs = [...this.tabs, id];
      save("tabs", this.tabs.join(","));
    }
    if (this.id === id) return;
    this.id = id;
    save("document", id);
    this.pages.clear();
    this.#loading.clear();
    this.messages = [];
    this.hover = null;
    this.target = null;
    this.writing = null;
    this.doubts = [];
    this.checking = null;
    this.fix = null;
    this.selection = null;
    this.highlights = [];
    void this.#loadDoubts();
    void this.loadHighlights();
    const page = this.#places.get(id) ?? 1;
    this.look(page, true);
    if (page > 1) this.show({ page, line: -1, word: -1 }, "both");
    void this.#loadMessages();
  }

  /** Notes which page is in view, so that the backend reads it first. */
  look(page: number, force = false): void {
    if (!this.id || (page === this.page && !force)) return;
    this.page = page;
    this.#places.set(this.id, page);
    void api.viewed(this.id, page).catch(() => {});
  }

  show(spot: Spot, where: "scan" | "text" | "both"): void {
    this.target = { spot, in: where };
  }

  goTo(page: number): void {
    this.look(page);
    this.show({ page, line: -1, word: -1 }, "both");
  }

  load(number: number, again = false): Promise<void> {
    const running = this.#loading.get(number);
    if (running && !again) return running;
    const id = this.id;
    if (!id || (this.pages.has(number) && !again)) return Promise.resolve();
    const work = (async () => {
      const page = await this.try(() => api.page(id, number));
      if (page && this.id === id) this.pages.set(number, page);
    })().finally(() => {
      if (this.#loading.get(number) === work) this.#loading.delete(number);
    });
    this.#loading.set(number, work);
    return work;
  }

  #reloadPages(): void {
    for (const number of this.pages.keys()) void this.load(number, true);
  }

  async #loadMessages(): Promise<void> {
    const id = this.id;
    if (!id) return;
    const messages = await this.try(() => api.messages(id));
    if (!messages || this.id !== id) return;
    this.messages = messages;
    if (!messages.some((m) => m.state === "thinking")) this.writing = null;
  }

  async #on(event: ServerEvent): Promise<void> {
    if (event.type === "queue") {
      const queue = await this.try(() => api.queue());
      if (!queue) return;
      this.paused = queue.paused;
      this.gentle = !!queue.gentle;
      if (queue.reason) this.say(`${queue.reason}. Reading is paused until you resume it.`);
      return;
    }
    if (event.type === "writing") {
      if (event.document === this.id && event.message && event.text)
        this.writing = { message: event.message, text: event.text };
      return;
    }
    if (event.type === "highlights") {
      if (event.document === this.id) this.#highlightsChanged();
      return;
    }
    if (event.type === "doubts") {
      if (event.document === this.id) this.#doubtsChanged();
      return;
    }
    if (event.type === "message") {
      if (event.document === this.id) await this.#loadMessages();
      return;
    }
    if (event.type === "page" && event.document && event.number && event.status) {
      const { document, number, status, seconds = null, angle, aspect } = event;
      const shape = angle != null && aspect != null ? { angle, aspect } : {};
      this.docs = this.docs.map((d) =>
        d.id !== document
          ? d
          : {
              ...d,
              pages: d.pages.map((p) => (p.number === number ? { ...p, status, seconds, ...shape } : p)),
            },
      );
      const doc = this.docs.find((d) => d.id === document);
      const open = doc?.pages.some((p) => p.status === "queued" || p.status === "running");
      if (doc?.prepare && !open) {
        await this.setPrepare(doc.id, false);
        if (doc.id !== this.id) this.say(`${doc.name} is ready`);
      }
      if (document === this.id && status === "done") {
        this.#doubtsChanged();
        this.#highlightsChanged();
      }
      if (document === this.id && status !== "running" && this.pages.has(number))
        await this.load(number, true);
      return;
    }
    const docs = await this.try(() => api.documents());
    if (!docs) return;
    this.docs = docs;
    for (const id of this.tabs) if (!docs.some((d) => d.id === id)) this.close(id);
    if (event.document === this.id) {
      this.#reloadPages();
      this.#doubtsChanged();
      this.#highlightsChanged();
    }
  }

  async setPrepare(id: string, prepare: boolean): Promise<void> {
    const doc = await this.try(() => api.setPrepare(id, prepare));
    if (doc) this.docs = this.docs.map((d) => (d.id === id ? doc : d));
  }

  async add(
    file: File,
    choice: Parameters<typeof api.add>[1],
  ): Promise<"opened" | "failed" | "locked"> {
    let locked = false;
    const doc = await this.try(async () => {
      try {
        return await api.add(file, choice);
      } catch (problem) {
        locked = problem instanceof ApiError && problem.status === 423;
        throw problem;
      }
    });
    if (!doc) return locked ? "locked" : "failed";
    if (!this.docs.some((d) => d.id === doc.id)) this.docs = [doc, ...this.docs];
    this.open(doc.id);
    return "opened";
  }

  edit(line: Line, text: string): Promise<boolean> {
    if (text.trim() === line.text) {
      this.drafted(line, line.text);
      return Promise.resolve(true);
    }
    const work = (async () => {
      const page = await this.try(() => api.edit(line.id, text, line.text));
      if (page) {
        this.drafted(line, page.lines.find((l) => l.id === line.id)?.text ?? text, true);
        this.pages.set(page.number, page);
        void this.#offerOthers(line, text.trim());
      } else this.#reloadPages();
      if (this.selection?.line === line.id) this.selection = null;
      this.#doubtsChanged();
      this.#highlightsChanged();
      return !!page;
    })();
    this.#saving = work;
    return work;
  }

  /** Whether the text of an open line differs from the saved one. */
  isDraft(id: number, text: string): boolean {
    for (const page of this.pages.values()) {
      const line = page.lines.find((l) => l.id === id);
      if (line) return line.text !== text;
    }
    return false;
  }

  /** Waits until the last correction has arrived. */
  async finish(): Promise<void> {
    await this.#saving;
  }

  setZoom(zoom: number): void {
    this.zoom = Math.min(5, Math.max(0.4, zoom));
  }

  /** Puts all pages that could not be read back in the queue. */
  async readFailed(): Promise<void> {
    const doc = this.doc;
    const failed = doc?.pages.filter((p) => p.status === "failed" || p.status === "cancelled") ?? [];
    if (!doc || !failed.length) return;
    await this.try(async () => {
      for (const page of failed) await api.readAgain(doc.id, page.number);
      if (this.paused) await this.setPaused(false);
      this.say(`Reading ${failed.length === 1 ? "1 page" : `${failed.length} pages`} again`);
    });
  }

  setScale(scale: number): void {
    this.scale = Math.min(3, Math.max(0.6, Math.round(scale * 100) / 100));
    save("scale", String(this.scale));
  }

  async loadHighlights(): Promise<void> {
    const id = this.id;
    if (!id || this.panel !== "highlights") return;
    const found = await this.try(() => api.highlights(id));
    if (found && this.id === id) this.highlights = found;
  }

  #highlightsChanged(): void {
    clearTimeout(this.#highlightTimer);
    this.#highlightTimer = window.setTimeout(() => void this.loadHighlights(), 200);
  }

  /** Highlights text. With a note, the panel opens to write it. */
  async highlight(anchor: Anchor, color: Color, withNote: boolean): Promise<boolean> {
    const id = this.id;
    if (!id) return false;
    const added = await this.try(() => api.addHighlight(id, anchor, color));
    if (!added || this.id !== id) return false;
    this.pages.set(added.page.number, added.page);
    getSelection()?.removeAllRanges();
    if (withNote) {
      this.noting = added.id;
      this.panel = "highlights";
    }
    return true;
  }

  async changeHighlight(key: number, change: { color?: Color; note?: string }): Promise<void> {
    const page = await this.try(() => api.changeHighlight(key, change));
    if (page && this.pages.has(page.number)) this.pages.set(page.number, page);
  }

  async deleteHighlight(key: number): Promise<void> {
    const page = await this.try(() => api.deleteHighlight(key));
    if (page && this.pages.has(page.number)) this.pages.set(page.number, page);
  }

  async setKind(number: number, block: number, kind: Kind): Promise<void> {
    const id = this.id;
    if (!id) return;
    const page = await this.try(() => api.setKind(id, number, block, kind));
    if (page && this.id === id) this.pages.set(number, page);
  }

  async step(back: boolean): Promise<void> {
    const id = this.id;
    if (!id) return;
    const done = await this.try(() => (back ? api.undo(id) : api.redo(id)));
    if (!done) return;
    if (done.label) {
      this.say(`${back ? "Undone" : "Redone"}: ${done.label}`);
      // The place may be out of sight, so show what has changed.
      if (done.page && done.line)
        this.show({ page: done.page, line: done.line, word: -1 }, "both");
    }
    else this.say(back ? "Nothing to undo" : "Nothing to redo");
  }

  async replace(
    replacement: string,
    places: Place[],
    later: string | null = null,
  ): Promise<boolean> {
    const id = this.id;
    if (!id) return false;
    return !!(await this.try(() => api.replace(id, replacement, places, later)));
  }

  async ask(text: string, anchor: Anchor | null = null): Promise<boolean> {
    const id = this.id;
    if (!id || !text.trim()) return false;
    this.panel = "chat";
    const sent = await this.try(() =>
      api.ask(id, {
        text,
        page: this.page,
        anchor,
        auto_apply: this.autoApply,
        helper: this.has(this.helper) ? this.helper : "local",
      }),
    );
    await this.#loadMessages();
    return !!sent;
  }

  async setGentle(gentle: boolean): Promise<void> {
    const queue = await this.try(() => api.setGentle(this.paused, gentle));
    if (!queue) return;
    this.gentle = !!queue.gentle;
    this.say(gentle ? "Reading now rests after each page. It takes about half as long again" : "Reading at full speed");
  }

  async setPaused(paused: boolean): Promise<void> {
    this.paused = (await this.try(() => api.setPaused(paused)))?.paused ?? this.paused;
  }
}

export const editor = new Editor();
