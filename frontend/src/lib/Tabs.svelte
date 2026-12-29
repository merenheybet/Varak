<script lang="ts">
  import { editor } from "./editor.svelte";
  import Icon from "./Icon.svelte";

  const share = (id: string) => {
    const pages = editor.docs.find((d) => d.id === id)?.pages ?? [];
    return pages.length ? pages.filter((p) => p.status === "done").length / pages.length : 1;
  };
</script>

<!-- As on the Mac, a single document needs no tab. -->
{#if editor.tabs.length > 1 || (editor.tabs.length && !editor.id)}
  <div class="tabs" role="tablist" aria-label="Open documents">
    {#each editor.tabs as id (id)}
      {@const name = editor.docs.find((d) => d.id === id)?.name ?? "…"}
      <div class={["tab", id === editor.id && "active"]}>
        <button class="plain close" aria-label="Close {name}" onclick={() => editor.close(id)}>
          <Icon name="close" size={12} />
        </button>
        <button
          class="plain name"
          role="tab"
          aria-selected={id === editor.id}
          title={name}
          onclick={() => editor.open(id)}
          onauxclick={(event) => event.button === 1 && editor.close(id)}
        >
          <span>{name}</span>
        </button>
        {#if share(id) < 1}
          <small title="Read so far">{Math.floor(share(id) * 100)}%</small>
        {/if}
      </div>
    {/each}
  </div>
{/if}

<style>
  .tabs {
    display: flex;
    flex: none;
    gap: 2px;
    margin: 0 var(--gap) var(--gap);
    padding: 2px;
    border-radius: var(--capsule);
    background: var(--fill);
    overflow-x: auto;
    scrollbar-width: none;
  }

  /* All of the same width, as in Safari and the Finder. */
  .tab {
    flex: 1 1 0;
    display: flex;
    align-items: center;
    min-width: 120px;
    height: 26px;
    padding: 0 4px;
    border-radius: var(--capsule);
    color: var(--secondary);
  }

  .tab:hover {
    background: var(--fill);
  }

  .active,
  .active:hover {
    background: var(--raised);
    box-shadow: 0 1px 3px rgb(0 0 0 / 14%);
    color: var(--label);
  }

  .name,
  .name:hover:not(:disabled) {
    flex: 1;
    min-width: 0;
    min-height: 24px;
    background: none;
  }

  span {
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .close {
    min-width: 20px;
    min-height: 20px;
    padding: 0;
    border-radius: 10px;
    opacity: 0;
  }

  .tab:hover .close,
  .close:focus-visible {
    opacity: 1;
  }

  small {
    padding-right: 6px;
    font-variant-numeric: tabular-nums;
  }
</style>
