<script lang="ts">
  import { tick } from "svelte";
  import { api, type Doc, type Line, type Way } from "./api";
  import { editor } from "./editor.svelte";
  import LineText from "./LineText.svelte";
  import { near } from "./near";

  let { info, doc, forced }: { info: Doc["pages"][number]; doc: string; forced: boolean } =
    $props();

  let visible = $state(false);
  let height = $state(700);
  let editing = $state<number | null>(null);
  let draft = $state("");
  let field = $state<HTMLTextAreaElement | HTMLInputElement>();
  let node: HTMLElement;

  const shown = $derived(visible || forced || editing !== null);
  const page = $derived(shown ? editor.pages.get(info.number) : undefined);
  const number = $derived(page?.lines.find((l) => l.role === "page_number"));
  const textLines = $derived(page?.lines.filter((l) => l.role === "text") ?? []);
  const byId = $derived(new Map(page?.lines.map((l) => [l.id, l])));
  const commented = $derived(
    new Set(editor.messages.map((m) => m.line_id).filter((id) => id !== null)),
  );

  $effect(() => {
    if (shown) void editor.load(info.number);
  });

  // Remembers the real height, so that unloading a page does not move the others.
  $effect(() => {
    if (!page) return;
    const watcher = new ResizeObserver(() => (height = node.offsetHeight));
    watcher.observe(node);
    return () => watcher.disconnect();
  });

  /** Where in the line the user clicked. */
  function caretAt(event: MouseEvent, line: Line): number {
    const holder = (event.currentTarget as HTMLElement).querySelector("[data-line]");
    const spot = document.caretRangeFromPoint?.(event.clientX, event.clientY);
    if (!holder || !spot || !holder.contains(spot.startContainer)) return line.text.length;
    const before = document.createRange();
    before.selectNodeContents(holder);
    before.setEnd(spot.startContainer, spot.startOffset);
    return before.toString().length;
  }

  async function begin(line: Line, caret: number) {
    draft = line.text;
    editing = line.id;
    await tick();
    field?.focus();
    field?.setSelectionRange(caret, caret);
  }

  function click(event: MouseEvent, line: Line) {
    const word = (event.target as HTMLElement).closest<HTMLElement>("[data-word]");
    editor.show(
      { page: info.number, line: line.id, word: Number(word?.dataset.word ?? -1) },
      "scan",
    );
    // Dragging selects text for a comment instead.
    if (getSelection()?.isCollapsed !== false) void begin(line, caretAt(event, line));
  }

  async function finish(line: Line, next = false) {
    if (editing !== line.id) return;
    const text = draft;
    editing = null;
    if (next && page) {
      const following = textLines[textLines.indexOf(line) + 1];
      if (following) void begin(following, 0);
    }
    await editor.edit(line, text);
  }

  function key(event: KeyboardEvent, line: Line) {
    if (event.isComposing) return;
    if (event.key === "Enter") {
      event.preventDefault();
      void finish(line, true);
    } else if (event.key === "Escape") {
      editing = null;
    }
  }

  const waiting: Record<string, string> = {
    queued: "Waiting to be read…",
    running: "Reading this page…",
    cancelled: "This page was not read.",
  };
</script>

<div
  class="page"
  data-page={info.number}
  bind:this={node}
  style:min-height={page ? null : `${height}px`}
  {@attach near((now) => (visible = now))}
>
  <h2 class={{ full: editor.view === "full" }}>
    Page {info.number}
    {#if number && editing === number.id}
      <input
        aria-label="Printed page number"
        bind:this={field}
        bind:value={draft}
        onkeydown={(event) => key(event, number)}
        onblur={() => finish(number)}
      />
    {:else if number}
      <button
        class="plain"
        title="The number printed on this page. Click to correct it."
        onclick={() => {
          editor.show({ page: info.number, line: number.id, word: 0 }, "scan");
          void begin(number, number.text.length);
        }}>printed: <LineText line={number} /></button
      >
    {/if}
    {#if info.status === "done"}
      <select
        aria-label="Read page {info.number} again"
        title="Lines you have corrected stay as they are"
        value=""
        onchange={(event) => {
          const helper = event.currentTarget.value as Way;
          event.currentTarget.value = "";
          void editor.try(() => api.readAgain(doc, info.number, helper));
        }}
      >
        <option value="" disabled>Read again…</option>
        <option value="fast">fast, on this computer</option>
        <option value="accurate">accurately, on this computer</option>
        {#each ["server", "cloud"] as const as helper (helper)}
          {#if editor.has(helper)}
            <option value={helper}>send this page to {editor.nameOf(helper)}</option>
          {/if}
        {/each}
      </select>
    {/if}
  </h2>
  {#if info.status !== "done"}
    <p class="status">
      {info.status === "failed"
        ? `This page could not be read: ${info.error ?? "unknown reason"}`
        : waiting[info.status]}
      {#if info.status === "failed" || info.status === "cancelled"}
        <button onclick={() => editor.try(() => api.readAgain(doc, info.number))}>
          Read again
        </button>
      {/if}
    </p>
  {/if}
  {#if page && editor.view === "lines"}
    {#each textLines as line, index (line.id)}
      <div class="row">
        <span class={["number", commented.has(line.id) && "noted"]}>{index + 1}</span>
        {#if editing === line.id}
          <textarea
            rows="1"
            dir={line.direction === "rtl" ? "rtl" : "ltr"}
            spellcheck="false"
            aria-label="Line {index + 1}"
            bind:this={field}
            bind:value={draft}
            onkeydown={(event) => key(event, line)}
            onblur={() => finish(line)}
          ></textarea>
        {:else}
          <div
            class="text"
            role="button"
            tabindex="0"
            dir={line.direction === "rtl" ? "rtl" : "ltr"}
            onclick={(event) => click(event, line)}
            onkeydown={(event) => {
              if (event.key === "Enter") {
                event.preventDefault();
                void begin(line, line.text.length);
              }
            }}
          >
            <LineText {line} />
          </div>
        {/if}
      </div>
    {/each}
  {:else if page}
    {#each page.paragraphs as ids (ids[0])}
      <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_noninteractive_element_interactions -->
      <p
        dir={byId.get(ids[0]!)?.direction === "rtl" ? "rtl" : "ltr"}
        onclick={(event) => {
          const at = event.target as HTMLElement;
          const line = at.closest<HTMLElement>("[data-line]");
          const word = at.closest<HTMLElement>("[data-word]");
          if (line && getSelection()?.isCollapsed !== false)
            editor.show(
              {
                page: info.number,
                line: Number(line.dataset.line),
                word: Number(word?.dataset.word ?? -1),
              },
              "scan",
            );
        }}
      >
        {#each ids as id, index (id)}
          {@const line = byId.get(id)}
          {#if line}
            {@const joins = line.joins_next && index < ids.length - 1}
            <LineText {line} dropHyphen={joins && !line.keeps_hyphen} />{joins ||
            index === ids.length - 1 ||
            /[\u3040-\u30ff\u3400-\u9fff。、」]$/.test(line.text)
              ? ""
              : " "}
          {/if}
        {/each}
      </p>
    {/each}
  {/if}
</div>

<style>
  .page {
    padding: 8px 0 20px;
    border-bottom: 1px solid var(--rule);
  }

  h2 {
    margin: 0 0 6px 52px;
    font-size: 12px;
    font-weight: 600;
    color: var(--muted);
  }

  h2 button {
    padding: 0 4px;
    font-size: 12px;
    font-weight: 400;
    color: var(--muted);
  }

  h2 input {
    width: 70px;
    padding: 0 4px;
    border: 1px solid var(--green);
    border-radius: 3px;
    font-size: 12px;
  }

  h2 select {
    width: 106px;
    margin-left: 6px;
    border: 0;
    background: none;
    font-size: 12px;
    color: var(--muted);
    opacity: 0;
  }

  .page:hover h2 select,
  h2 select:focus {
    opacity: 1;
  }

  .full {
    margin-left: 32px;
  }

  .status {
    margin: 12px 24px 12px 52px;
    color: var(--muted);
  }

  .row {
    display: grid;
    grid-template-columns: 40px minmax(0, 1fr);
    gap: 12px;
  }

  .row:hover {
    background: var(--soft);
  }

  .number {
    text-align: right;
    color: var(--muted);
    font-size: 12px;
    line-height: 24px;
    user-select: none;
    border-right: 2px solid transparent;
    padding-right: 6px;
  }

  .noted {
    border-color: var(--mark);
  }

  .text,
  textarea {
    font-size: 14.5px;
    line-height: 24px;
    padding: 0 16px 0 4px;
    min-height: 24px;
  }

  .text {
    cursor: text;
    overflow-wrap: anywhere;
  }

  textarea {
    display: block;
    width: 100%;
    border: 0;
    margin: 0;
    resize: none;
    field-sizing: content;
    background: #fff;
    box-shadow: inset 0 0 0 1px var(--green);
    border-radius: 3px;
  }

  p:not(.status) {
    margin: 0 auto 14px;
    padding: 0 32px;
    max-width: 78ch;
    font-size: 17px;
    line-height: 1.7;
    overflow-wrap: anywhere;
  }
</style>
