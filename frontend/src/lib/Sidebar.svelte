<script lang="ts">
  import { api } from "./api";
  import { editor } from "./editor.svelte";

  let { add }: { add: () => void } = $props();

  let sure = $state<string | null>(null);

  function remove(id: string) {
    // A second click confirms.
    if (sure !== id) {
      sure = id;
      setTimeout(() => (sure = null), 3000);
      return;
    }
    sure = null;
    void editor.try(() => api.remove(id));
  }

  const marks = { queued: "·", running: "◌", done: "", failed: "!", cancelled: "–" };
</script>

<nav aria-label="Documents and pages">
  <button class="add" onclick={add}>Open file…</button>
  <h2>Documents</h2>
  <ul class="docs">
    {#each editor.docs as doc (doc.id)}
      {@const done = doc.pages.filter((p) => p.status === "done").length}
      <li class={{ active: doc.id === editor.id }}>
        <button class="plain" onclick={() => editor.open(doc.id)} title={doc.name}>
          {doc.name}
          {#if done < doc.pages.length}<small>{done} of {doc.pages.length} read</small>{/if}
        </button>
        <button
          class={["plain", "remove", sure === doc.id && "sure"]}
          onclick={() => remove(doc.id)}
          aria-label="Delete {doc.name}"
        >
          {sure === doc.id ? "Delete?" : "✕"}
        </button>
      </li>
    {/each}
  </ul>
  {#if editor.doc}
    <h2>Pages</h2>
    <ul class="pages">
      {#each editor.doc.pages as page (page.number)}
        <li class={{ active: page.number === editor.page }}>
          <button
            class="plain"
            onclick={() => editor.goTo(page.number)}
            aria-label="Page {page.number}, {page.status}"
          >
            {page.number}<i class={page.status}>{marks[page.status]}</i>
          </button>
        </li>
      {/each}
    </ul>
  {/if}
</nav>

<style>
  nav {
    display: flex;
    flex-direction: column;
    height: 100%;
    background: var(--side);
    color: var(--side-text);
  }

  .add {
    margin: 10px;
    background: var(--green);
    border-color: var(--green);
    color: #fff;
  }

  .add:hover:not(:disabled) {
    background: var(--green-dark);
  }

  h2 {
    margin: 0;
    padding: 6px 12px;
    font-size: 12px;
    font-weight: 600;
    background: var(--bar);
  }

  ul {
    list-style: none;
    margin: 0;
    padding: 4px 0;
    overflow-y: auto;
  }

  .docs {
    max-height: 40%;
    flex: none;
  }

  .docs li {
    display: flex;
  }

  .docs li > button:first-child {
    flex: 1;
    min-width: 0;
    text-align: left;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  small {
    display: block;
    opacity: 0.7;
  }

  .plain {
    border-radius: 0;
  }

  li button.plain:hover:not(:disabled) {
    background: rgb(255 255 255 / 12%);
  }

  .remove {
    opacity: 0;
  }

  li:hover .remove,
  .remove:focus-visible,
  .sure {
    opacity: 1;
  }

  .sure {
    background: var(--danger);
  }

  .active {
    background: var(--side-active);
  }

  .pages {
    flex: 1;
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(44px, 1fr));
    align-content: start;
  }

  .pages button {
    width: 100%;
  }

  i {
    font-style: normal;
    margin-left: 3px;
    opacity: 0.8;
  }

  .failed {
    color: var(--mark);
    font-weight: 700;
    opacity: 1;
  }
</style>
