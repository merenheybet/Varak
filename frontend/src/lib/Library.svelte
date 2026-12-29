<script lang="ts">
  import { api, type Doc } from "./api";
  import { commands, keysOf, type Item } from "./commands.svelte";
  import { editor } from "./editor.svelte";
  import Icon from "./Icon.svelte";
  import Menu from "./Menu.svelte";

  type Column = "name" | "pages" | "language" | "created";
  let query = $state("");
  let sort = $state<{ by: Column; down: boolean }>({ by: "created", down: true });
  let menu = $state<{ doc: Doc; x: number; y: number; right?: boolean } | null>(null);

  const names = { auto: "Automatic", en: "English", de: "German", tr: "Turkish", ar: "Arabic", el: "Greek", ja: "Japanese" };
  const columns: [Column, string][] = [
    ["name", "Name"],
    ["pages", "Pages"],
    ["language", "Language"],
    ["created", "Date Added"],
  ];
  const done = (doc: Doc) => doc.pages.filter((p) => p.status === "done").length;
  const keys: Record<Column, (doc: Doc) => string | number> = {
    name: (doc) => doc.name,
    pages: (doc) => doc.pages.length,
    language: (doc) => names[doc.language],
    created: (doc) => doc.created,
  };
  const shown = $derived.by(() => {
    const key = keys[sort.by];
    const wanted = query.trim().toLowerCase();
    const found = editor.docs.filter((d) => d.name.toLowerCase().includes(wanted));
    found.sort((a, b) => {
      const [x, y] = [key(a), key(b)];
      return typeof x === "string" ? x.localeCompare(String(y)) : x - Number(y);
    });
    return sort.down ? found.reverse() : found;
  });

  const actions = (doc: Doc): (Item | null)[] => [
    { title: "Open", run: () => editor.open(doc.id) },
    null,
    {
      title: "Read All Pages Again…",
      run: () =>
        (editor.alert = {
          title: `Read all ${doc.pages.length} pages of “${doc.name}” again?`,
          text: "This can take a while. Lines you have corrected stay as they are.",
          action: "Read Again",
          run: () => void editor.try(() => api.readAll(doc.id)),
        }),
    },
    null,
    {
      title: "Delete…",
      danger: true,
      run: () =>
        (editor.alert = {
          title: `Delete “${doc.name}”?`,
          text: "Its text, corrections, highlights and notes are deleted too. The original file on your computer stays. You can’t undo this.",
          action: "Delete",
          danger: true,
          run: () => void editor.try(() => api.remove(doc.id)),
        }),
    },
  ];
</script>

<section aria-label="All files">
  {#if !editor.docs.length}
    <div class="empty">
      <h1>Open a Document to Begin</h1>
      <p>Drop a PDF or a picture here, or choose a file.</p>
      <button class="main" onclick={commands.open.run}>Open…</button>
      <small>{keysOf("mod+o")}</small>
    </div>
  {:else}
    <div class="tools">
      <input type="search" placeholder="Search by name" aria-label="Search by name" bind:value={query} />
    </div>
    <table>
      <thead>
        <tr>
          {#each columns as [column, title] (column)}
            <th
              class={column}
              aria-sort={sort.by === column ? (sort.down ? "descending" : "ascending") : undefined}
            >
              <button
                class="plain"
                onclick={() =>
                  (sort = { by: column, down: sort.by === column ? !sort.down : column === "created" })}
              >
                {title}{#if sort.by === column}<Icon name={sort.down ? "down" : "up"} size={11} />{/if}
              </button>
            </th>
          {/each}
          <th class="end"></th>
        </tr>
      </thead>
      <tbody>
        {#each shown as doc (doc.id)}
          <tr
            oncontextmenu={(event) => {
              event.preventDefault();
              menu = { doc, x: event.clientX, y: event.clientY };
            }}
          >
            <td class="name">
              <button class="plain" onclick={() => editor.open(doc.id)}>
                <strong>{doc.name}</strong>
              </button>
            </td>
            <td class="pages">
              {#if done(doc) < doc.pages.length}
                <progress max={doc.pages.length} value={done(doc)} aria-label="Pages read"></progress>
                {done(doc)} of {doc.pages.length} read
              {:else}{doc.pages.length}{/if}
            </td>
            <td>{names[doc.language]}{doc.accurate ? ", accurate" : ""}</td>
            <td>{new Date(doc.created * 1000).toLocaleDateString()}</td>
            <td class="end">
              <button
                class="plain"
                aria-label="Actions for {doc.name}"
                aria-haspopup="menu"
                onclick={(event) => {
                  const box = event.currentTarget.getBoundingClientRect();
                  menu = { doc, x: box.right, y: box.bottom + 4, right: true };
                }}><Icon name="more" /></button
              >
            </td>
          </tr>
        {:else}
          <tr><td class="none" colspan="5">No document has this name.</td></tr>
        {/each}
      </tbody>
    </table>
  {/if}
</section>
{#if menu}<Menu items={actions(menu.doc)} at={menu} close={() => (menu = null)} />{/if}

<style>
  section {
    flex: 1;
    display: flex;
    flex-direction: column;
    min-height: 0;
    overflow-y: auto;
    margin: 0 var(--gap) var(--gap);
    border-radius: var(--panel);
    background: var(--content);
  }

  .empty {
    display: grid;
    justify-items: center;
    gap: 10px;
    margin: auto;
    padding: 20px;
    text-align: center;
  }

  .empty p {
    margin-bottom: 8px;
    color: var(--secondary);
  }

  .tools {
    display: flex;
    justify-content: flex-end;
    padding: 10px 16px;
  }

  input {
    width: 220px;
  }

  table {
    width: calc(100% - 16px);
    margin: 0 8px 8px;
    border-spacing: 0;
  }

  thead {
    position: sticky;
    top: 0;
    z-index: 1;
    background: var(--content);
  }

  th {
    padding: 0 10px;
    border-bottom: 1px solid var(--separator);
    text-align: left;
    font-weight: 400;
    color: var(--secondary);
  }

  th button {
    margin-left: -6px;
    font-size: 11px;
  }

  td {
    height: 34px;
    padding: 0 10px;
    white-space: nowrap;
    color: var(--secondary);
    font-variant-numeric: tabular-nums;
  }

  tbody tr:nth-child(even) td {
    background: color-mix(in srgb, var(--fill) 50%, transparent);
  }

  tbody tr:hover td {
    background: var(--fill);
  }

  td:first-child {
    border-radius: var(--radius) 0 0 var(--radius);
  }

  td:last-child {
    border-radius: 0 var(--radius) var(--radius) 0;
  }

  /* Takes the room that is left, and shortens long names. */
  .name {
    width: 100%;
    max-width: 0;
    padding-left: 16px;
  }

  .name strong {
    overflow: hidden;
    text-overflow: ellipsis;
  }

  td.name button,
  td.name button:hover:not(:disabled) {
    justify-content: flex-start;
    width: 100%;
    min-height: 34px;
    padding: 0;
    background: none;
    color: var(--label);
  }

  strong {
    font-weight: 400;
  }

  progress {
    width: 60px;
    margin-right: 6px;
    vertical-align: 1px;
  }

  .none {
    padding: 40px;
    text-align: center;
  }
</style>
