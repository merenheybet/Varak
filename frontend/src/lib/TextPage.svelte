<script lang="ts">
  import { tick } from "svelte";
  import { api, type Doc, type Kind, type Line, type Section, type Way } from "./api";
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
  let starting = 0;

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

  $effect(() => {
    if (editor.dropped) editing = null;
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
    // Dragging or a double click selects text for a comment instead. A second click
    // needs a moment to arrive, so editing waits for it.
    clearTimeout(starting);
    if (event.detail > 1 || getSelection()?.isCollapsed === false) return;
    const caret = caretAt(event, line);
    starting = window.setTimeout(() => {
      if (getSelection()?.isCollapsed !== false) void begin(line, caret);
    }, 300);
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
      // The correction is given up, also for the word that is being checked.
      editor.drafted(line, line.text);
    }
  }

  const kinds: [Kind, string][] = [
    ["title", "Title"],
    ["heading", "Heading"],
    ["text", "Text"],
    ["table", "Table"],
    ["caption", "Caption"],
    ["footnote", "Footnote"],
    ["aside", "Note in the margin"],
    ["figure", "Text in a picture"],
    ["header", "Page header"],
    ["footer", "Page footer"],
    ["number", "Page number"],
  ];

  type Cell = NonNullable<Section["table"]>["rows"][number][number];

  /** The cells of a row, with empty ones where the table has none. */
  function filled(row: Cell[], columns: number): Cell[] {
    const result: Cell[] = [];
    let column = 0;
    const fill = (until: number) => {
      for (; column < until; column++) result.push({ column, span: 1, parts: [] });
    };
    row.forEach((cell, index) => {
      fill(cell.column);
      const span = Math.min(cell.span, (row[index + 1]?.column ?? columns) - cell.column);
      result.push({ ...cell, span });
      column = cell.column + span;
    });
    fill(columns);
    return result;
  }

  /** Shows the clicked word on the scan. */
  function find(event: MouseEvent) {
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
        <option value="" disabled>Read Again…</option>
        <option value="fast">Fast, on This Computer</option>
        <option value="accurate">Accurate, on This Computer</option>
        {#each ["server", "cloud"] as const as helper (helper)}
          {#if editor.has(helper)}
            <option value={helper}>Send This Page to {editor.nameOf(helper)}</option>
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
          Read Again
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
            data-edits={line.id}
            oninput={() => editor.drafted(line, draft)}
            onkeydown={(event) => key(event, line)}
            onblur={() => finish(line)}
          ></textarea>
          {#if line.original && line.original !== draft}
            <!-- Without the default action, the line stays open. -->
            <button
              class="plain origin"
              title="Use what was read from the scan"
              dir={line.direction === "rtl" ? "rtl" : "ltr"}
              onmousedown={(event) => event.preventDefault()}
              onclick={() => {
                draft = line.original;
                editor.drafted(line, draft);
              }}><small>Read as</small> <bdi>{line.original}</bdi></button
            >
          {/if}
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
    <!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
    <div class="reading" onclick={find}>
      {#each page.sections as section, place (`${place} ${section.block}`)}
        <section class="is-{section.kind}">
          {#if section.block !== null}
            <select
              aria-label="What this section is"
              title="What this section is"
              value={section.kind}
              onclick={(event) => event.stopPropagation()}
              onchange={(event) =>
                editor.setKind(info.number, section.block!, event.currentTarget.value as Kind)}
            >
              {#each kinds as [kind, name] (kind)}<option value={kind}>{name}</option>{/each}
            </select>
          {/if}
          {#if section.table}
            {@render grid(section.table)}
          {/if}
          {#each section.paragraphs as ids (ids[0])}
            <svelte:element
              this={section.kind === "title" || section.kind === "heading" ? "h3" : "p"}
              dir={byId.get(ids[0]!)?.direction === "rtl" ? "rtl" : "ltr"}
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
            </svelte:element>
          {/each}
        </section>
      {/each}
    </div>
  {/if}
</div>

{#snippet grid(table: NonNullable<Section["table"]>)}
  {@const first = byId.get(table.rows[0]?.[0]?.parts[0]?.line ?? -1)}
  <div class="wide">
    <table dir={first?.direction === "rtl" ? "rtl" : "ltr"}>
      <tbody>
        {#each table.rows as row, index (index)}
          <tr class={{ head: index < table.heads }}>
            {#each filled(row, table.columns) as cell (cell.column)}
              <td colspan={cell.span}>
                {#each cell.parts as part (`${part.line} ${part.start}`)}
                  {@const line = byId.get(part.line)}
                  {#if line}<LineText {line} start={part.start} end={part.end} />{" "}{/if}
                {/each}
              </td>
            {/each}
          </tr>
        {/each}
      </tbody>
    </table>
  </div>
{/snippet}

<style>
  .page {
    padding: 8px 0 20px;
    border-bottom: 1px solid var(--separator);
  }

  .page:last-child {
    border: 0;
  }

  h2 {
    margin: 0 0 6px 60px;
    font-size: 11px;
    line-height: 20px;
    font-weight: 650;
    color: var(--secondary);
  }

  h2 button.plain {
    min-height: 20px;
    padding: 0 4px;
    font-size: 12px;
    font-weight: 400;
    color: var(--secondary);
  }

  h2 input {
    width: 70px;
    padding: 0 4px;
    border: 1px solid var(--accent-ink);
    border-radius: 5px;
    font-size: 12px;
  }

  h2 select {
    width: 116px;
    min-height: 24px;
    margin-left: 6px;
    border: 0;
    background-color: var(--fill);
    font-size: 12px;
    font-weight: 500;
    color: var(--secondary);
    opacity: 0.55;
  }

  .page:hover h2 select,
  h2 select:focus-visible {
    opacity: 1;
  }

  .full {
    margin-left: 32px;
  }

  .status {
    margin: 12px 24px 12px 60px;
    color: var(--secondary);
  }

  /* Not a grid: WebKit keeps the height of its rows when text wraps in a narrower pane. */
  .row {
    display: flex;
    gap: 12px;
    margin: 0 8px;
    border-radius: 6px;
  }

  .row > :not(.number) {
    flex: 1;
    min-width: 0;
  }

  .row:has(textarea) {
    flex-wrap: wrap;
    row-gap: 0;
  }

  .row > .origin {
    flex: 1 0 100%;
    justify-content: flex-start;
    gap: 8px;
    min-height: 24px;
    padding: 0 16px 0 56px;
    font-weight: 400;
    color: var(--secondary);
    white-space: normal;
    text-align: start;
  }

  .row:hover {
    background: var(--fill);
  }

  .number {
    flex: none;
    width: 40px;
    text-align: right;
    color: var(--secondary);
    font-size: calc(12px * var(--scale, 1));
    line-height: calc(24px * var(--scale, 1));
    user-select: none;
    border-right: 2px solid transparent;
    padding-right: 6px;
  }

  .noted {
    border-color: var(--found);
  }

  .text,
  textarea {
    font-size: calc(14.5px * var(--scale, 1));
    line-height: calc(24px * var(--scale, 1));
    padding: 0 16px 0 4px;
    min-height: calc(24px * var(--scale, 1));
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
    background: var(--field);
    box-shadow: inset 0 0 0 1.5px var(--accent-ink);
    border-radius: 6px;
  }

  .reading section {
    position: relative;
    max-width: 760px;
    margin: 0 auto;
  }

  /* Tables need all the room there is. */
  .reading .is-table {
    max-width: none;
  }

  .reading section:hover {
    background: linear-gradient(var(--separator), var(--separator)) 16px 0 / 2px 100% no-repeat;
  }

  /* Only there when it is needed. */
  .reading select {
    position: absolute;
    top: -2px;
    right: 8px;
    max-width: 130px;
    border: 1px solid var(--separator);
    border-radius: 4px;
    background: var(--raised);
    color: var(--secondary);
    font-size: 11px;
    opacity: 0;
  }

  .reading section:hover > select,
  .reading select:focus-visible {
    opacity: 1;
  }

  .reading h3 {
    margin: 0 0 10px;
    padding: 0 32px;
    font-size: calc(17px * var(--scale, 1));
    line-height: 1.4;
  }

  .reading .is-title h3 {
    font-size: calc(21px * var(--scale, 1));
  }

  .reading :is(.is-header, .is-footer, .is-number, .is-aside) p,
  .reading :is(.is-footnote, .is-caption, .is-figure) p {
    font-size: calc(12px * var(--scale, 1));
    color: var(--secondary);
  }

  .reading .is-caption p {
    font-style: italic;
  }

  .wide {
    margin: 0 32px 14px;
    overflow-x: auto;
  }

  table {
    border-collapse: collapse;
    font-size: calc(12.5px * var(--scale, 1));
    line-height: 1.35;
  }

  td {
    padding: 2px 8px;
    border: 1px solid var(--separator);
    vertical-align: top;
    white-space: nowrap;
  }

  .head td {
    background: var(--fill);
    font-weight: 600;
    white-space: normal;
  }

  /* Finished text is set like a book. Lines stay plain, because they are for comparing. */
  .reading {
    font-family: ui-serif, "New York", "Sitka Text", Cambria, Georgia, serif;
  }

  p:not(.status) {
    margin: 0 0 14px;
    padding: 0 32px;
    font-size: calc(17px * var(--scale, 1));
    line-height: 1.7;
    overflow-wrap: anywhere;
  }
</style>
