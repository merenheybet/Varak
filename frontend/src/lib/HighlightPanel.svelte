<script lang="ts">
  import type { Color, Highlight } from "./api";
  import Colors from "./Colors.svelte";
  import { editor } from "./editor.svelte";
  import { cut } from "./text";

  const LIMIT = 300;
  let shown = $state<"all" | "user" | "scan" | "notes">("all");
  let color = $state<Color | null>(null);
  let sure = $state<number | null>(null);
  const names = { all: "All", user: "Mine", scan: "From the scan", notes: "With a note" };
  const items = $derived(
    editor.highlights.filter(
      (h) =>
        (shown === "all" || (shown === "notes" ? !!h.note : h.source === shown)) &&
        (!color || h.color === color),
    ),
  );

  function show(item: Highlight) {
    const line = editor.pages.get(item.page)?.lines.find((l) => l.id === item.line);
    const word = line?.words.findIndex((w) => w.end > item.start) ?? 0;
    editor.show({ page: item.page, line: item.line, word: Math.max(0, word) }, "both");
    editor.look(item.page);
  }

  /** A new note is open for writing right away. */
  function focus(node: HTMLTextAreaElement, key: number) {
    if (editor.noting !== key) return;
    node.focus();
    node.scrollIntoView({ block: "center" });
    editor.noting = null;
  }
</script>

<aside aria-label="Highlights">
  <header>
    <h2>Highlights</h2>
    <button class="plain" onclick={() => (editor.panel = null)} aria-label="Close">✕</button>
  </header>
  <div class="filter">
    <select aria-label="Which highlights" bind:value={shown}>
      {#each Object.entries(names) as [value, name] (value)}<option {value}>{name}</option>{/each}
    </select>
    <Colors chosen={color} pick={(picked) => (color = color === picked ? null : picked)} />
  </div>
  {#if !items.length}
    <p>
      {editor.highlights.length
        ? "None of the highlights match."
        : "Select text and pick a colour to highlight it. Words marked with a highlighter on the scan appear here once their page has been read."}
    </p>
  {/if}
  <ul>
    {#each items.slice(0, LIMIT) as item (item.id)}
      <li class={item.color}>
        <button class="plain" onclick={() => show(item)} title="Show this place">
          <small>Page {item.page}{item.source === "scan" ? ", on the scan" : ""}</small>
          <bdi>{cut(item.text, item.start, item.end)}</bdi>
        </button>
        <textarea
          rows="1"
          placeholder="Add a note"
          aria-label="Note"
          value={item.note}
          use:focus={item.id}
          onchange={(event) => editor.changeHighlight(item.id, { note: event.currentTarget.value.trim() })}
        ></textarea>
        <div>
          <Colors chosen={item.color} pick={(picked) => editor.changeHighlight(item.id, { color: picked })} />
          <button
            class="plain"
            onclick={() => {
              // A note takes work to write, so removing one needs a second click.
              if (item.note && sure !== item.id) sure = item.id;
              else void editor.deleteHighlight(item.id);
            }}>{sure === item.id ? "Really remove?" : "Remove"}</button
          >
        </div>
      </li>
    {/each}
  </ul>
  {#if items.length > LIMIT}<p>and {items.length - LIMIT} more. Choose a colour to see fewer.</p>{/if}
</aside>

<style>
  aside {
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 12px;
    overflow-y: auto;
    background: var(--soft);
    border-left: 1px solid var(--rule);
  }

  header,
  .filter,
  li div {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 8px;
  }

  h2 {
    margin: 0;
    font-size: 14px;
  }

  select {
    padding: 4px 6px;
    border: 1px solid var(--rule);
    border-radius: 4px;
    background: var(--paper);
  }

  p {
    margin: 0;
    color: var(--muted);
  }

  ul {
    display: grid;
    gap: 10px;
    margin: 0;
    padding: 0;
    list-style: none;
  }

  li {
    padding: 8px;
    border: 1px solid var(--rule);
    border-left: 5px solid var(--shade);
    border-radius: 6px;
    background: var(--paper);
  }

  li > button {
    display: block;
    width: 100%;
    padding: 0;
    text-align: start;
  }

  small {
    display: block;
    color: var(--muted);
  }

  bdi {
    background: var(--shade);
    overflow-wrap: anywhere;
  }

  textarea {
    display: block;
    width: 100%;
    margin: 8px 0;
    padding: 5px 7px;
    border: 1px solid var(--rule);
    border-radius: 4px;
    resize: none;
    field-sizing: content;
  }
</style>
