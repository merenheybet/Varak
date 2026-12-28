<script lang="ts">
  import { api, type Doc } from "./api";
  import { editor } from "./editor.svelte";

  let { add }: { add: () => void } = $props();

  let sure = $state<string | null>(null);
  let query = $state("");

  const names = { auto: "Automatic", en: "English", de: "German", tr: "Turkish", ar: "Arabic", el: "Greek", ja: "Japanese" };
  const shown = $derived(
    editor.docs.filter((d) => d.name.toLowerCase().includes(query.trim().toLowerCase())),
  );
  const done = (doc: Doc) => doc.pages.filter((p) => p.status === "done").length;

  /** Runs work after a second click. */
  function confirm(key: string, work: () => Promise<unknown>) {
    if (sure !== key) {
      sure = key;
      setTimeout(() => (sure = null), 3000);
      return;
    }
    sure = null;
    void editor.try(work);
  }
</script>

<section aria-label="All files">
  <header>
    <h1>All files</h1>
    {#if editor.docs.length > 5}
      <input type="search" placeholder="Search by name" aria-label="Search" bind:value={query} />
    {/if}
    <button class="main" onclick={add}>Open file…</button>
  </header>
  <ul>
    {#each shown as doc (doc.id)}
      <li>
        <button class="open" onclick={() => editor.open(doc.id)}>
          <strong>{doc.name}</strong>
          <span>
            {names[doc.language]}{doc.accurate ? ", read accurately" : ""} ·
            {doc.pages.length === 1 ? "1 page" : `${doc.pages.length} pages`} ·
            {new Date(doc.created * 1000).toLocaleDateString()}
          </span>
        </button>
        {#if done(doc) < doc.pages.length}
          <progress max={doc.pages.length} value={done(doc)}></progress>
          <span class="count">{done(doc)}/{doc.pages.length} read</span>
        {/if}
        <button
          class={["plain", sure === `read ${doc.id}` && "sure"]}
          title="Lines you have corrected stay as they are"
          onclick={() => confirm(`read ${doc.id}`, () => api.readAll(doc.id))}
        >
          {sure === `read ${doc.id}` ? "Read all pages again?" : "Read again"}
        </button>
        <button
          class={["plain", sure === `delete ${doc.id}` && "sure"]}
          onclick={() => confirm(`delete ${doc.id}`, () => api.remove(doc.id))}
        >
          {sure === `delete ${doc.id}` ? "Really delete?" : "Delete"}
        </button>
      </li>
    {:else}
      <li class="empty">
        {editor.docs.length ? "No file has this name." : "Drop a PDF or a picture here to start."}
      </li>
    {/each}
  </ul>
</section>

<style>
  section {
    max-width: 900px;
    width: 100%;
    margin: 0 auto;
    padding: 28px 20px;
    overflow-y: auto;
  }

  header {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 16px;
  }

  h1 {
    flex: 1;
    margin: 0;
    font-size: 24px;
  }

  input {
    padding: 5px 10px;
    border: 1px solid var(--rule);
    border-radius: 999px;
  }

  ul {
    list-style: none;
    margin: 0;
    padding: 0;
    border-top: 1px solid var(--rule);
  }

  li {
    display: flex;
    align-items: center;
    gap: 12px;
    border-bottom: 1px solid var(--rule);
  }

  li:hover {
    background: var(--soft);
  }

  .open {
    flex: 1;
    min-width: 0;
    border: 0;
    border-radius: 0;
    background: none;
    padding: 12px 8px;
    text-align: left;
  }

  strong {
    display: block;
    font-weight: 600;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  span,
  .empty {
    color: var(--muted);
  }

  .empty {
    padding: 40px 8px;
    justify-content: center;
  }

  progress {
    width: 120px;
    accent-color: var(--green);
  }

  .count {
    min-width: 90px;
  }

  .sure {
    background: var(--danger) !important;
    color: #fff;
  }
</style>
