// What is open and what the user is pointing at. Views read this, api.ts fills it.
import { SvelteMap } from "svelte/reactivity";
import {
  api,
  ApiError,
  listen,
  type Anchor,
  type Doc,
  type Language,
  type Line,
  type Message,
  type Page,
  type Place,
  type ServerEvent,
} from "./api";
import type { Spot } from "./text";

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
  panel = $state<"chat" | "find" | null>(null);
  autoApply = $state(saved("auto-apply", "no") === "yes");
  paused = $state(false);
  connected = $state(true);
  notice = $state<string | null>(null);

  #loading = new Map<number, Promise<void>>();
  #noticeTimer = 0;

  start(): () => void {
    void this.refresh(true);
    return listen(
      (event) => void this.#on(event),
      (connected) => {
        // Anything may have happened while the connection was down.
        if (connected && !this.connected) void this.refresh();
        this.connected = connected;
      },
    );
  }

  setView(view: "lines" | "full"): void {
    this.view = view;
    save("view", view);
  }

  setAutoApply(on: boolean): void {
    this.autoApply = on;
    save("auto-apply", on ? "yes" : "no");
  }

  say(text: string): void {
    this.notice = text;
    clearTimeout(this.#noticeTimer);
    this.#noticeTimer = window.setTimeout(() => (this.notice = null), 5000);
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
      this.paused = (await api.queue()).paused;
    });
    if (first) {
      const last = saved("document", "");
      const start = this.docs.find((d) => d.id === last) ?? this.docs[0];
      if (start) this.open(start.id);
    } else if (this.id) {
      this.#reloadPages();
      void this.#loadMessages();
    }
  }

  open(id: string): void {
    if (this.id === id) return;
    this.id = id;
    save("document", id);
    this.pages.clear();
    this.#loading.clear();
    this.messages = [];
    this.hover = null;
    this.target = null;
    this.look(1, true);
    void this.#loadMessages();
  }

  /** Notes which page is in view, so that the backend reads it first. */
  look(page: number, force = false): void {
    if (!this.id || (page === this.page && !force)) return;
    this.page = page;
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
    if (messages && this.id === id) this.messages = messages;
  }

  async #on(event: ServerEvent): Promise<void> {
    if (event.type === "queue") {
      this.paused = (await this.try(() => api.queue()))?.paused ?? this.paused;
      return;
    }
    if (event.type === "message") {
      if (event.document === this.id) await this.#loadMessages();
      return;
    }
    if (event.type === "page" && event.document && event.number && event.status) {
      const { document, number, status } = event;
      this.docs = this.docs.map((d) =>
        d.id !== document
          ? d
          : {
              ...d,
              pages: d.pages.map((p) => (p.number === number ? { ...p, status } : p)),
            },
      );
      if (document === this.id && status !== "running" && this.pages.has(number))
        await this.load(number, true);
      return;
    }
    const docs = await this.try(() => api.documents());
    if (!docs) return;
    this.docs = docs;
    if (this.id && !docs.some((d) => d.id === this.id)) {
      this.id = null;
      this.pages.clear();
      if (docs[0]) this.open(docs[0].id);
    } else if (event.document === this.id) this.#reloadPages();
  }

  async add(file: File, language: Language, handwritten: boolean): Promise<boolean> {
    const doc = await this.try(() => api.add(file, language, handwritten));
    if (!doc) return false;
    if (!this.docs.some((d) => d.id === doc.id)) this.docs = [doc, ...this.docs];
    this.open(doc.id);
    return true;
  }

  async edit(line: Line, text: string): Promise<void> {
    if (text.trim() === line.text) return;
    const page = await this.try(() => api.edit(line.id, text, line.text));
    if (page) this.pages.set(page.number, page);
    else this.#reloadPages();
  }

  async step(back: boolean): Promise<void> {
    const id = this.id;
    if (!id) return;
    const done = await this.try(() => (back ? api.undo(id) : api.redo(id)));
    if (!done) return;
    if (done.label) this.say(`${back ? "Undone" : "Redone"}: ${done.label}`);
    else this.say(back ? "Nothing to undo" : "Nothing to redo");
  }

  async replace(replacement: string, places: Place[]): Promise<boolean> {
    const id = this.id;
    if (!id) return false;
    return !!(await this.try(() => api.replace(id, replacement, places)));
  }

  async ask(text: string, anchor: Anchor | null = null): Promise<boolean> {
    const id = this.id;
    if (!id || !text.trim()) return false;
    this.panel = "chat";
    const sent = await this.try(() =>
      api.ask(id, { text, page: this.page, anchor, auto_apply: this.autoApply }),
    );
    await this.#loadMessages();
    return !!sent;
  }

  async setPaused(paused: boolean): Promise<void> {
    this.paused = (await this.try(() => api.setPaused(paused)))?.paused ?? this.paused;
  }
}

export const editor = new Editor();
