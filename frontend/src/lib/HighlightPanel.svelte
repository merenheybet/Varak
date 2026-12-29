<script lang="ts">
  import type { Color, Highlight } from "./api";
  import Colors from "./Colors.svelte";
  import { editor } from "./editor.svelte";
  import Icon from "./Icon.svelte";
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
    <button class="plain" onclick={() => (editor.panel = null)} aria-label="Close"><Icon name="close" size={12} /></button>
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
    height: 100%;
  }

  header {
    flex: none;
    display: flex;
    align-items: center;
    height: 36px;
    padding: 0 4px 0 14px;
    border-bottom: 1px solid var(--separator);
  }

  h2 {
    flex: 1;
  }

  .filter,
  li div {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 8px;
  }

  .filter {
    flex-wrap: wrap;
    padding: 12px 14px;
  }

  p {
    padding: 0 14px;
    color: var(--secondary);
  }

  ul {
    flex: 1;
    display: grid;
    align-content: start;
    gap: 8px;
    margin: 0;
    padding: 0 14px 14px;
    list-style: none;
    overflow-y: auto;
  }

  li {
    padding: 10px;
    border-radius: 8px;
    background: var(--content);
    box-shadow: 0 0 0 0.5px var(--separator);
  }

  li > button.plain,
  li > button.plain:hover:not(:disabled) {
    display: block;
    width: 100%;
    padding: 0;
    background: none;
    text-align: start;
    white-space: normal;
  }

  small {
    display: block;
    margin-bottom: 3px;
  }

  bdi {
    background: var(--shade);
    overflow-wrap: anywhere;
  }

  textarea {
    display: block;
    width: 100%;
    margin: 8px 0;
    resize: none;
    field-sizing: content;
  }
</style>
