// The only file that talks to the backend.
import type { components } from "./contract";

type Schemas = components["schemas"];
export type Doc = Schemas["Document"];
export type Page = Schemas["Page"];
export type Line = Schemas["Line"];
export type Word = Schemas["Word"];
export type Match = Schemas["Match"];
export type Message = Schemas["Message"];
export type Anchor = Schemas["Anchor"];
export type Place = Schemas["Place"];
export type ServerEvent = Schemas["Event"];
export type Language = Doc["language"];
export type Helper = Doc["reader"];
export type Format = "docx" | "txt" | "md" | "pdf";
export type Highlight = Schemas["HighlightInText"];
export type Color = Highlight["color"];
export type Section = Page["sections"][number];
export type Kind = Section["kind"];
export type Doubt = Schemas["Doubt"];
export type Way = NonNullable<Schemas["ReadAgain"]["reader"]>;
export type Settings = Schemas["Settings"];

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

// The desktop window sets these. In the browser, the development server helps.
const { url = "", token = "" } =
  (window as { OCRLLM?: { url?: string; token?: string } }).OCRLLM ?? {};
const base = `${url}/api/v1`;

async function call(method: string, path: string, body?: unknown): Promise<Response> {
  const headers: Record<string, string> = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined && !(body instanceof FormData))
    headers["Content-Type"] = "application/json";
  const answer = await fetch(base + path, {
    method,
    headers,
    body:
      body === undefined || body instanceof FormData ? body : JSON.stringify(body),
  });
  if (answer.ok) return answer;
  const detail = await answer.json().catch(() => null);
  const reason =
    typeof detail?.detail === "string" ? detail.detail : `Error ${answer.status}`;
  throw new ApiError(answer.status, reason);
}

const json = async <T>(method: string, path: string, body?: unknown): Promise<T> =>
  (await call(method, path, body)).json();

export const api = {
  documents: () => json<Doc[]>("GET", "/documents"),
  document: (id: string) => json<Doc>("GET", `/documents/${id}`),
  add(
    file: File,
    choice: {
      language: Language;
      accurate: boolean;
      prepare: boolean;
      reader: Helper;
      password: string;
    },
  ) {
    const form = new FormData();
    form.append("file", file);
    for (const [name, value] of Object.entries(choice)) form.append(name, String(value));
    return json<Doc>("POST", "/documents", form);
  },
  setPrepare: (id: string, prepare: boolean) =>
    json<Doc>("PATCH", `/documents/${id}`, { prepare }),
  readAll: (id: string) => call("POST", `/documents/${id}/ocr`),
  remove: (id: string) => call("DELETE", `/documents/${id}`),
  page: (id: string, number: number) =>
    json<Page>("GET", `/documents/${id}/pages/${number}`),
  highlights: (id: string) => json<Highlight[]>("GET", `/documents/${id}/highlights`),
  addHighlight: (id: string, anchor: Anchor, color: Color) =>
    json<Schemas["HighlightAdded"]>("POST", `/documents/${id}/highlights`, { anchor, color }),
  changeHighlight: (key: number, change: { color?: Color; note?: string }) =>
    json<Page>("PATCH", `/highlights/${key}`, change),
  deleteHighlight: (key: number) => json<Page>("DELETE", `/highlights/${key}`),
  setKind: (id: string, number: number, block: number, kind: Kind) =>
    json<Page>("PATCH", `/documents/${id}/pages/${number}/sections/${block}`, { kind }),
  /** angle only keeps the browser from showing an older picture of a turned page. */
  image: async (id: string, number: number, width: number, angle: number) =>
    (
      await call("GET", `/documents/${id}/pages/${number}/image?width=${width}&turned=${angle}`)
    ).blob(),
  readAgain: (id: string, number: number, reader: Way | null = null) =>
    call("POST", `/documents/${id}/pages/${number}/ocr`, { reader }),
  viewed: (document: string, number: number) =>
    call("PUT", "/viewed", { document, number }),
  queue: () => json<Schemas["QueueState"]>("GET", "/queue"),
  setPaused: (paused: boolean) => json<Schemas["QueueState"]>("PUT", "/queue", { paused }),
  setGentle: (paused: boolean, gentle: boolean) => json<Schemas["QueueState"]>("PUT", "/queue", { paused, gentle }),
  edit: (line: number, text: string, expected: string) =>
    json<Page>("PATCH", `/lines/${line}`, { text, expected }),
  search: (id: string, query: string) =>
    json<Match[]>("POST", `/documents/${id}/search`, { query }),
  replace: (id: string, replacement: string, places: Place[], later: string | null) =>
    json<Schemas["Changed"]>("POST", `/documents/${id}/replace`, {
      replacement,
      places,
      later,
    }),
  export: async (
    id: string,
    choice: { format: Format; first: number; last: number; breaks: boolean; by_line: boolean; edges: boolean; marks: boolean; doubts: number },
  ) => {
    const query = new URLSearchParams(
      Object.entries(choice).map(([name, value]) => [name, String(value)]),
    );
    return (await call("GET", `/documents/${id}/export?${query}`)).blob();
  },
  doubts: (id: string, least: number) =>
    json<Doubt[]>("GET", `/documents/${id}/doubts?least=${least}`),
  confirm: (doubt: Doubt) =>
    json<Page>("POST", `/lines/${doubt.line}/confirm`, { word: doubt.word, text: doubt.text }),
  undo: (id: string) => json<Schemas["Step"]>("POST", `/documents/${id}/undo`),
  redo: (id: string) => json<Schemas["Step"]>("POST", `/documents/${id}/redo`),
  messages: (id: string) => json<Message[]>("GET", `/documents/${id}/messages`),
  ask: (id: string, ask: Schemas["Ask"]) =>
    json<Message>("POST", `/documents/${id}/messages`, ask),
  clearMessages: (id: string) => call("DELETE", `/documents/${id}/messages`),
  apply: (message: number, matches: number[], later: boolean) =>
    json<Message>("POST", `/messages/${message}/apply`, { matches, later }),
  reject: (message: number) => json<Message>("POST", `/messages/${message}/reject`),
  assistant: () => json<Schemas["AssistantState"]>("GET", "/assistant"),
  prepare: () => call("POST", "/assistant/prepare"),
  backups: () => json<Schemas["Backup"][]>("GET", "/backups"),
  restore: (name: string) => call("POST", `/backups/${name}/restore`),
  settings: () => json<Settings>("GET", "/settings"),
  setHelper: (name: "server" | "cloud", change: Schemas["ServerChange"]) =>
    json<Settings>("PUT", `/settings/${name}`, change),
  test: (name: "server" | "cloud") =>
    json<Schemas["TestResult"]>("POST", `/settings/${name}/test`),
};

/** Calls onEvent for every server event, and reconnects for as long as needed. */
export function listen(
  onEvent: (event: ServerEvent) => void,
  onState: (connected: boolean) => void,
): () => void {
  const stop = new AbortController();
  (async () => {
    while (!stop.signal.aborted) {
      try {
        const answer = await fetch(`${base}/events`, {
          headers: token ? { Authorization: `Bearer ${token}` } : {},
          signal: stop.signal,
        });
        if (!answer.ok || !answer.body) throw new Error("no stream");
        onState(true);
        const reader = answer.body.pipeThrough(new TextDecoderStream()).getReader();
        let rest = "";
        for (;;) {
          const { done, value } = await reader.read();
          if (done) break;
          const parts = (rest + value).split("\n\n");
          rest = parts.pop()!;
          for (const part of parts)
            if (part.startsWith("data: ")) onEvent(JSON.parse(part.slice(6)));
        }
      } catch {
        // Try again below.
      }
      if (stop.signal.aborted) return;
      onState(false);
      await new Promise((done) => setTimeout(done, 1000));
    }
  })();
  return () => stop.abort();
}
