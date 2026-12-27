<script lang="ts">
  import { editor } from "./editor.svelte";

  const share = (id: string) => {
    const pages = editor.docs.find((d) => d.id === id)?.pages ?? [];
    return pages.length ? pages.filter((p) => p.status === "done").length / pages.length : 1;
  };
</script>

<div class="tabs" role="tablist" aria-label="Open documents">
  <button
    class={["home", !editor.id && "active"]}
    role="tab"
    aria-selected={!editor.id}
    onclick={() => editor.home()}
  >
    All files
  </button>
  {#each editor.tabs as id (id)}
    {@const name = editor.docs.find((d) => d.id === id)?.name ?? "…"}
    <div class={["tab", id === editor.id && "active"]}>
      <button
        role="tab"
        aria-selected={id === editor.id}
        title={name}
        onclick={() => editor.open(id)}
        onauxclick={(event) => event.button === 1 && editor.close(id)}
      >
        {name}
      </button>
      <button class="close" aria-label="Close {name}" onclick={() => editor.close(id)}>✕</button>
      {#if share(id) < 1}<i style:width="{share(id) * 100}%"></i>{/if}
    </div>
  {/each}
</div>

<style>
  .tabs {
    display: flex;
    gap: 2px;
    padding: 4px 8px 0;
    background: var(--bar);
    overflow-x: auto;
    scrollbar-width: none;
  }

  button {
    border: 0;
    border-radius: 6px 6px 0 0;
    background: none;
    color: inherit;
    white-space: nowrap;
  }

  .home,
  .tab {
    flex: none;
    height: 30px;
    color: var(--side-text);
    background: var(--side);
    border-radius: 6px 6px 0 0;
  }

  .tab {
    position: relative;
    display: flex;
    max-width: 240px;
    overflow: hidden;
  }

  .tab button:first-child {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    padding: 0 4px 0 12px;
  }

  .close {
    padding: 0 8px;
    font-size: 11px;
    opacity: 0.6;
  }

  .close:hover {
    opacity: 1;
  }

  .home:hover:not(.active),
  .tab:hover:not(.active) {
    background: #3e4b60;
  }

  button:hover:not(:disabled) {
    background: none;
  }

  .active {
    background: var(--paper);
    color: var(--text);
  }

  i {
    position: absolute;
    left: 0;
    bottom: 0;
    height: 3px;
    background: var(--green);
  }
</style>
