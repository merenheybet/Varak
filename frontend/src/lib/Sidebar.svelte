<script lang="ts">
  import { editor } from "./editor.svelte";

  const marks = { queued: "·", running: "◌", done: "", failed: "!", cancelled: "–" };
  const done = $derived(editor.doc?.pages.filter((p) => p.status === "done").length ?? 0);
</script>

<nav aria-label="Pages">
  {#if editor.doc}
    <h2>Pages</h2>
    {#if done < editor.doc.pages.length}
      <div class="status">
        <progress max={editor.doc.pages.length} value={done}></progress>
        {done}/{editor.doc.pages.length} read
      </div>
    {/if}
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

  .status {
    padding: 8px 12px 2px;
    font-size: 12px;
  }

  progress {
    display: block;
    width: 100%;
    accent-color: var(--green);
  }

  .plain {
    border-radius: 0;
  }

  li button.plain:hover:not(:disabled) {
    background: rgb(255 255 255 / 12%);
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
