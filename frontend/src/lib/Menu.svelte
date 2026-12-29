<script lang="ts">
  import { tick } from "svelte";
  import type { Item } from "./commands.svelte";

  let {
    items,
    at,
    close,
  }: {
    /** null draws a line between groups. */
    items: (Item | null)[];
    at: { x: number; y: number; right?: boolean };
    close: () => void;
  } = $props();

  let node: HTMLElement;
  let shift = $state({ x: 0, y: 0 });

  $effect(() => {
    const before = document.activeElement as HTMLElement | null;
    void tick().then(() => {
      const box = node.getBoundingClientRect();
      shift = {
        x: Math.min(0, innerWidth - 8 - box.right) + Math.max(0, 8 - box.left),
        y: Math.min(0, innerHeight - 8 - box.bottom),
      };
      node.focus();
    });
    return () => before?.focus();
  });

  function move(event: KeyboardEvent) {
    const buttons = [...node.querySelectorAll<HTMLElement>("button:not(:disabled)")];
    const now = buttons.indexOf(document.activeElement as HTMLElement);
    if (event.key === "ArrowDown") buttons[(now + 1) % buttons.length]?.focus();
    else if (event.key === "ArrowUp") buttons.at(now <= 0 ? -1 : now - 1)?.focus();
    else if (event.key === "Escape" || event.key === "Tab") close();
    else return;
    event.preventDefault();
    event.stopPropagation();
  }
</script>

<!-- Catches the click that closes the menu, so that it does nothing else. -->
<div
  class="behind"
  role="presentation"
  onpointerdown={close}
  oncontextmenu={(event) => {
    event.preventDefault();
    close();
  }}
></div>
<div
  class="menu"
  role="menu"
  tabindex="-1"
  bind:this={node}
  onkeydown={move}
  style:top="{at.y + shift.y}px"
  style:left={at.right ? null : `${at.x + shift.x}px`}
  style:right={at.right ? `${innerWidth - at.x}px` : null}
>
  {#each items as item, index (index)}
    {#if item}
      <button
        role="menuitem"
        class={{ danger: item.danger }}
        disabled={item.enabled === false}
        onclick={() => {
          close();
          item.run();
        }}
      >
        <span>{item.title}</span>
        {#if item.keys}<kbd>{item.keys}</kbd>{/if}
      </button>
    {:else}
      <hr />
    {/if}
  {/each}
</div>

<style>
  .behind {
    position: fixed;
    inset: 0;
    z-index: 30;
  }

  .menu {
    position: fixed;
    z-index: 31;
    min-width: 200px;
    max-height: calc(100vh - 16px);
    overflow-y: auto;
    padding: 5px;
    border-radius: 10px;
    background: var(--raised);
    box-shadow:
      0 0 0 0.5px var(--separator),
      0 8px 28px var(--shadow);
  }

  button {
    display: flex;
    justify-content: space-between;
    gap: 24px;
    width: 100%;
    min-height: 24px;
    padding: 0 10px;
    border-radius: 5px;
    background: none;
  }

  button:hover:not(:disabled),
  button:focus-visible {
    background: var(--accent);
    color: var(--on-accent);
    outline: none;
  }

  kbd {
    font: inherit;
    color: var(--tertiary);
  }

  button:hover:not(:disabled) kbd,
  button:focus-visible kbd {
    color: inherit;
  }

  hr {
    margin: 5px 10px;
    border: 0;
    border-top: 1px solid var(--separator);
  }
</style>
