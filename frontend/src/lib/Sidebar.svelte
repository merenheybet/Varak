<script lang="ts">
  import { commands, item } from "./commands.svelte";
  import { editor } from "./editor.svelte";
  import Icon from "./Icon.svelte";
  import Thumbnail from "./Thumbnail.svelte";

  let list: HTMLElement;
  let pictures = $state(editor.pictures);
  const done = $derived(editor.doc?.pages.filter((p) => p.status === "done").length ?? 0);
  const total = $derived(editor.doc?.pages.length ?? 0);
  const open = $derived(
    editor.doc?.pages.some((p) => p.status === "queued" || p.status === "running") ?? false,
  );
  const words = {
    queued: "waiting to be read",
    running: "being read",
    done: "read",
    failed: "could not be read",
    cancelled: "not read",
  };

  // The current page stays in view while scrolling through the document.
  $effect(() => {
    list.querySelector(`[data-page="${editor.page}"]`)?.scrollIntoView({ block: "nearest" });
  });
</script>

<nav class="glass" aria-label="Pages">
  <!-- The window's own buttons are here. -->
  <div class="space" data-tauri-drag-region></div>
  <div class="head">
    <h2>Pages</h2>
    <button
      class="plain"
      aria-pressed={pictures}
      aria-label="Show page pictures"
      title={pictures ? "Show Numbers Only" : "Show Page Pictures"}
      onclick={() => editor.setPictures((pictures = !pictures))}
      ><Icon name={pictures ? "pages" : "picture"} size={16} /></button
    >
  </div>
  {#if done < total}
    <div class="status">
      <div>
        <progress max={total} value={done} aria-label="Pages read"></progress>
        <small>{done} of {total} read{editor.paused && open ? ", paused" : ""}</small>
      </div>
      {#if open}
        <button class="plain" aria-label={item("pause").title} title={item("pause").title} onclick={commands.pause.run}>
          <Icon name={editor.paused ? "play" : "pause"} size={16} />
        </button>
      {/if}
    </div>
  {/if}
  <ul class={{ pictures }} bind:this={list} data-scroll>
    {#each editor.doc?.pages ?? [] as page (page.number)}
      <li data-page={page.number}>
        <button
          class={["plain", page.number === editor.page && "active"]}
          aria-current={page.number === editor.page ? "page" : undefined}
          aria-label="Page {page.number}, {words[page.status]}"
          title={page.status === "done" ? null : `Page ${page.number}, ${words[page.status]}`}
          onclick={() => editor.goTo(page.number)}
        >
          {#if pictures}<Thumbnail {page} doc={editor.doc!.id} />{/if}
          <span class={{ unread: page.status !== "done" }}>
            {page.number}{#if page.status === "failed"}<Icon name="warning" size={13} />{/if}
          </span>
        </button>
      </li>
    {/each}
  </ul>
</nav>

<style>
  nav {
    flex: none;
    display: flex;
    flex-direction: column;
    width: 176px;
    min-height: 0;
    margin: var(--gap) 0 var(--gap) var(--gap);
    border-radius: var(--panel);
    overflow: hidden;
  }

  :global(.mac-window:not(.full-screen)) .space {
    flex: none;
    height: 40px;
  }

  .head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    height: 36px;
    padding: 0 6px 0 14px;
  }

  h2 {
    font-size: 11px;
    line-height: 14px;
    color: var(--secondary);
  }

  .status {
    display: flex;
    align-items: center;
    gap: 4px;
    padding: 0 6px 8px 14px;
  }

  .status div {
    flex: 1;
  }

  progress {
    display: block;
    width: 100%;
    margin-bottom: 3px;
  }

  ul {
    flex: 1;
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(36px, 1fr));
    align-content: start;
    gap: 2px;
    margin: 0;
    padding: 2px 10px 12px;
    list-style: none;
    overflow-y: auto;
  }

  ul.pictures {
    grid-template-columns: 1fr;
    gap: 6px;
  }

  button {
    font-variant-numeric: tabular-nums;
  }

  li button {
    width: 100%;
    min-width: 0;
  }

  .pictures button {
    flex-direction: column;
    gap: 5px;
    padding: 8px;
    border-radius: 10px;
  }

  .active,
  .active:hover:not(:disabled) {
    background: var(--accent);
    color: var(--on-accent);
  }

  /* Around a picture, a whole field of colour would outshine it. */
  .pictures .active,
  .pictures .active:hover:not(:disabled) {
    background: var(--fill-strong);
    color: inherit;
  }

  .pictures .active span {
    background: var(--accent);
    color: var(--on-accent);
  }

  .pictures span {
    padding: 1px 8px;
    border-radius: 9px;
  }

  span {
    display: inline-flex;
    align-items: center;
    gap: 3px;
  }

  /* Unread pages are lighter in weight as well, not only in colour. */
  li button {
    font-weight: 600;
  }

  button:not(.active) .unread {
    font-weight: 400;
    color: var(--secondary);
  }
</style>
