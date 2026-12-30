<script lang="ts">
  import { tick } from "svelte";
  import { editor } from "./editor.svelte";
  import Icon from "./Icon.svelte";
  import Thumbnail from "./Thumbnail.svelte";

  let list: HTMLElement;
  const words = {
    done: "read",
    running: "being read",
    queued: "waiting to be read",
    failed: "could not be read",
    cancelled: "not read",
  };

  $effect(() => {
    void editor.page;
    void editor.pictures;
    void tick().then(() =>
      list.querySelector(`[data-page="${editor.page}"]`)?.scrollIntoView({ block: "nearest" }),
    );
  });
</script>

<nav aria-label="Pages">
  <ul class={{ pictures: editor.pictures }} bind:this={list} data-scroll>
    {#each editor.doc?.pages ?? [] as page (page.number)}
      <li data-page={page.number}>
        <button
          class={["plain", page.number === editor.page && "active", page.status]}
          aria-current={page.number === editor.page ? "page" : undefined}
          aria-label="Page {page.number}, {words[page.status]}"
          title={page.status === "done" ? null : `Page ${page.number}, ${words[page.status]}`}
          onclick={() => editor.goTo(page.number)}
        >
          {#if editor.pictures}<div class="frame"><Thumbnail {page} doc={editor.doc!.id} /></div>{/if}
          <span>{page.number}{#if page.status === "failed"}<Icon name="warning" size={12} />{/if}</span>
        </button>
      </li>
    {/each}
  </ul>
</nav>

<style>
  nav {
    flex: none;
    width: 92px;
    min-height: 0;
  }

  ul {
    height: 100%;
    margin: 0;
    padding: 4px 0 12px;
    list-style: none;
    overflow-y: auto;
    scrollbar-width: none;
  }

  button,
  button:hover:not(:disabled) {
    width: 100%;
    background: none;
    font-variant-numeric: tabular-nums;
    font-size: 12px;
    color: var(--secondary);
  }

  .pictures button {
    flex-direction: column;
    gap: 4px;
    padding: 6px 8px;
  }

  .frame {
    width: 64px;
    border-radius: 5px;
    outline: 2px solid transparent;
    outline-offset: 3px;
  }

  .active .frame {
    outline-color: var(--accent);
  }

  button:hover .frame {
    outline-color: var(--fill-strong);
  }

  button.active:hover .frame {
    outline-color: var(--accent);
  }

  .queued .frame,
  .running .frame,
  .cancelled .frame,
  .failed .frame {
    opacity: 0.45;
  }

  span {
    display: inline-flex;
    align-items: center;
    gap: 3px;
    padding: 0 7px;
    border-radius: 7px;
  }

  .active span {
    background: var(--accent);
    color: var(--on-accent);
    font-weight: 650;
  }

  .failed span {
    color: var(--danger);
  }

  .failed.active span {
    color: var(--on-accent);
  }
</style>
