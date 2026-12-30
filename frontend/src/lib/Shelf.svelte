<script lang="ts">
  import { api, type Doc } from "./api";
  import { commands, keysOf, type Item } from "./commands.svelte";
  import { editor } from "./editor.svelte";
  import Icon from "./Icon.svelte";
  import Menu from "./Menu.svelte";
  import Thumbnail from "./Thumbnail.svelte";

  type Order = "created" | "name" | "pages" | "language";
  let query = $state("");
  let order = $state<Order>("created");
  let menu = $state<{ doc: Doc; x: number; y: number; right?: boolean } | null>(null);

  const names = { auto: "", en: "English", de: "German", tr: "Turkish", ar: "Arabic", el: "Greek", ja: "Japanese" };
  const done = (doc: Doc) => doc.pages.filter((p) => p.status === "done").length;
  const failed = (doc: Doc) => doc.pages.filter((p) => p.status === "failed" || p.status === "cancelled").length;
  const shown = $derived.by(() => {
    const wanted = query.trim().toLowerCase();
    const found = editor.docs.filter((d) => d.name.toLowerCase().includes(wanted));
    return found.sort((a, b) => {
      if (order === "created") return b.created - a.created;
      if (order === "pages") return b.pages.length - a.pages.length;
      if (order === "language" && a.language !== b.language) return names[a.language].localeCompare(names[b.language]);
      return a.name.localeCompare(b.name);
    });
  });

  function about(doc: Doc): string {
    const count = doc.pages.length === 1 ? "1 page" : `${doc.pages.length} pages`;
    return [count, names[doc.language], doc.accurate ? "accurate" : ""].filter(Boolean).join(" · ");
  }

  const actions = (doc: Doc): (Item | null)[] => [
    { title: "Open", run: () => editor.open(doc.id) },
    null,
    ...(failed(doc)
      ? [
          {
            title: `Read ${failed(doc)} Failed ${failed(doc) === 1 ? "Page" : "Pages"} Again`,
            run: () => {
              editor.open(doc.id);
              void editor.readFailed();
            },
          },
        ]
      : []),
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

<section aria-label="All files" data-scroll>
  {#if !editor.docs.length}
    <div class="empty">
      <h1>Open a document to begin</h1>
      <p>Drop a PDF or a picture here, or choose a file.</p>
      <button class="main" onclick={commands.open.run}>Open…</button>
      <small>{keysOf("mod+o")}</small>
    </div>
  {:else}
    <div class="top">
      <h1>Your documents</h1>
      <input type="search" placeholder="Search by name" aria-label="Search by name" bind:value={query} />
      <select aria-label="Sort by" bind:value={order}>
        <option value="created">Newest first</option>
        <option value="name">By name</option>
        <option value="pages">Longest first</option>
        <option value="language">By language</option>
      </select>
      <button class="main" onclick={commands.open.run}><Icon name="plus" size={16} /> Open…</button>
    </div>
    <ul>
      {#each shown as doc (doc.id)}
        <li
          oncontextmenu={(event) => {
            event.preventDefault();
            menu = { doc, x: event.clientX, y: event.clientY };
          }}
        >
          <button class="plain book" title={doc.name} onclick={() => editor.open(doc.id)}>
            <div class="cover"><div><Thumbnail page={doc.pages[0]!} doc={doc.id} width={600} /></div></div>
            <strong>{doc.name}</strong>
            {#if done(doc) < doc.pages.length}
              <progress max={doc.pages.length} value={done(doc)} aria-label="Pages read"></progress>
              <small>
                {done(doc)} of {doc.pages.length} read{failed(doc) ? `, ${failed(doc)} failed` : ""}
              </small>
            {:else}<small>{about(doc)}</small>{/if}
            <small>{new Date(doc.created * 1000).toLocaleDateString()}</small>
          </button>
          <button
            class="actions"
            aria-label="Actions for {doc.name}"
            aria-haspopup="menu"
            title="Actions"
            onclick={(event) => {
              const box = event.currentTarget.getBoundingClientRect();
              menu = { doc, x: box.right, y: box.bottom + 4, right: true };
            }}><Icon name="more" size={16} /></button
          >
        </li>
      {:else}
        <li class="none">No document has this name.</li>
      {/each}
    </ul>
  {/if}
</section>
{#if menu}<Menu items={actions(menu.doc)} at={menu} close={() => (menu = null)} />{/if}

<style>
  section {
    flex: 1;
    min-height: 0;
    padding: 20px 40px 40px;
    overflow-y: auto;
  }

  .empty {
    display: grid;
    align-content: center;
    justify-items: center;
    gap: 10px;
    height: 100%;
    text-align: center;
  }

  .empty p {
    margin-bottom: 8px;
    color: var(--secondary);
  }

  .top {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
    margin-bottom: 26px;
  }

  h1 {
    flex: 1;
  }

  input {
    width: 220px;
  }

  ul {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(168px, 1fr));
    gap: 28px 24px;
    margin: 0;
    padding: 0;
    list-style: none;
  }

  li {
    position: relative;
    min-width: 0;
  }

  .book,
  .book:hover:not(:disabled) {
    display: flex;
    flex-direction: column;
    align-items: stretch;
    gap: 2px;
    width: 100%;
    padding: 0;
    background: none;
    text-align: start;
    white-space: normal;
  }

  /* All covers have the same shape. Of taller pages, the upper part is shown. */
  .cover {
    aspect-ratio: 3 / 4;
    margin-bottom: 8px;
    border-radius: 8px;
    overflow: hidden;
    background: #fff;
    box-shadow:
      0 0 0 1px var(--separator),
      0 4px 14px rgb(20 24 40 / 12%);
    transition: transform 140ms ease-out, box-shadow 140ms ease-out;
  }

  .book:hover .cover {
    transform: translateY(-3px);
    box-shadow:
      0 0 0 1px var(--separator),
      0 10px 26px var(--shadow);
  }

  strong {
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    overflow: hidden;
    overflow-wrap: anywhere;
    font-weight: 600;
  }

  progress {
    width: 100%;
    margin: 5px 0 3px;
  }

  small {
    font-variant-numeric: tabular-nums;
  }

  .actions {
    position: absolute;
    top: 8px;
    right: 8px;
    min-width: 30px;
    min-height: 30px;
    padding: 0;
    background: var(--raised);
    box-shadow: 0 1px 5px var(--shadow);
    opacity: 0;
  }

  li:hover .actions,
  .actions:focus-visible {
    opacity: 1;
  }

  .none {
    grid-column: 1 / -1;
    padding: 40px;
    text-align: center;
    color: var(--secondary);
  }
</style>
