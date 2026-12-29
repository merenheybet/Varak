<script lang="ts">
  import { onMount } from "svelte";
  import Alert from "./lib/Alert.svelte";
  import ChatPanel from "./lib/ChatPanel.svelte";
  import { item, press, run } from "./lib/commands.svelte";
  import { editor } from "./lib/editor.svelte";
  import ExportDialog from "./lib/ExportDialog.svelte";
  import FindPanel from "./lib/FindPanel.svelte";
  import HighlightPanel from "./lib/HighlightPanel.svelte";
  import Library from "./lib/Library.svelte";
  import OpenDialog from "./lib/OpenDialog.svelte";
  import Preparing from "./lib/Preparing.svelte";
  import ScanPane from "./lib/ScanPane.svelte";
  import SettingsDialog from "./lib/SettingsDialog.svelte";
  import Sidebar from "./lib/Sidebar.svelte";
  import Tabs from "./lib/Tabs.svelte";
  import TextPane from "./lib/TextPane.svelte";
  import Toolbar from "./lib/Toolbar.svelte";

  let dropped = $state<File | null>(null);
  let dragging = $state(false);
  let share = $state(50);
  let panes = $state<HTMLElement>();
  let width = $state(innerWidth);
  /** The sidebar takes the whole height of the window, next to everything else. */
  const beside = $derived(
    !!editor.doc && !editor.doc.prepare && editor.sidebar && !editor.narrow,
  );
  // Below this, the pages list would leave too little room for scan and text.
  $effect(() => {
    editor.narrow = width < (editor.panel ? 1180 : 860);
  });

  onMount(() => {
    // The menu bar of a desktop window sends its commands here.
    const command = (event: Event) => run((event as CustomEvent<string>).detail);
    addEventListener("ocrllm-command", command);
    const stop = editor.start();
    return () => {
      stop();
      removeEventListener("ocrllm-command", command);
    };
  });

  // Tells a desktop window which of its menu items make sense now, and their names.
  $effect(() => {
    const shell = (window as { OCRLLM?: { menu?: (state: unknown) => void } }).OCRLLM;
    shell?.menu?.({
      document: item("find").enabled,
      sidebar: item("sidebar").title,
      highlights: item("highlights").title,
      chat: item("chat").title,
      pause: item("pause").title,
    });
  });

  function resize(event: PointerEvent) {
    const bar = event.currentTarget as HTMLElement;
    bar.setPointerCapture(event.pointerId);
    const move = (at: PointerEvent) => {
      const box = panes!.getBoundingClientRect();
      // Far enough from the edges that the divider can always be seen.
      share = Math.min(75, Math.max(25, ((at.clientX - box.left) / box.width) * 100));
    };
    bar.addEventListener("pointermove", move);
    bar.addEventListener("lostpointercapture", () =>
      bar.removeEventListener("pointermove", move), { once: true });
  }

  const hasFiles = (event: DragEvent) => !!event.dataTransfer?.types.includes("Files");
</script>

<svelte:window
  bind:innerWidth={width}
  onkeydown={press}
  ondragover={(event) => {
    event.preventDefault();
    dragging = hasFiles(event);
  }}
  ondragleave={(event) => {
    if (!event.relatedTarget) dragging = false;
  }}
  ondrop={(event) => {
    event.preventDefault();
    dragging = false;
    const file = event.dataTransfer?.files[0];
    if (!file) return;
    dropped = file;
    editor.sheet = "open";
  }}
/>

<div class="app">
  {#if beside}<Sidebar />{/if}
  <div class="rest">
    <Toolbar {beside} />
    <Tabs />
    {#if !editor.doc}
      <Library />
    {:else if editor.doc.prepare}
      <Preparing doc={editor.doc} />
    {:else}
      <main>
        <div class={["panes", editor.panes]} bind:this={panes} style:--share="{share}%">
          {#if editor.panes !== "text"}<ScanPane />{/if}
          {#if editor.panes === "both"}
            <!-- svelte-ignore a11y_no_noninteractive_element_interactions, a11y_no_noninteractive_tabindex -->
            <div
              class="divider"
              role="separator"
              aria-label="Width of the scan"
              aria-orientation="vertical"
              aria-valuenow={Math.round(share)}
              tabindex="0"
              onpointerdown={resize}
              ondblclick={() => (share = 50)}
              onkeydown={(event) => {
                if (event.key === "ArrowLeft") share = Math.max(25, share - 2);
                if (event.key === "ArrowRight") share = Math.min(75, share + 2);
              }}
            ></div>
          {/if}
          {#if editor.panes !== "scan"}<TextPane />{/if}
        </div>
        {#if editor.panel}
          <div class="inspector glass">
            {#if editor.panel === "chat"}<ChatPanel />
            {:else if editor.panel === "find"}<FindPanel />
            {:else}<HighlightPanel />{/if}
          </div>
        {/if}
      </main>
    {/if}
  </div>
  {#if !editor.connected}
    <div class="notice bad" role="alert">The connection to the backend was lost. Trying again…</div>
  {:else if editor.notice}
    <div class="notice glass dense" role="status">{editor.notice}</div>
  {/if}
  {#if dragging}<div class="drop">Drop to open</div>{/if}
</div>

{#if editor.sheet === "settings"}
  <SettingsDialog close={() => (editor.sheet = null)} />
{:else if editor.sheet === "export" && editor.doc}
  <ExportDialog doc={editor.doc} close={() => (editor.sheet = null)} />
{:else if editor.sheet === "open"}
  <OpenDialog
    file={dropped}
    close={() => {
      editor.sheet = null;
      dropped = null;
    }}
  />
{/if}
{#if editor.alert}<Alert />{/if}

<style>
  .app {
    display: flex;
    height: 100%;
  }

  .rest {
    flex: 1;
    display: flex;
    flex-direction: column;
    min-width: 0;
  }

  main {
    flex: 1;
    display: flex;
    gap: var(--gap);
    min-height: 0;
    padding: 0 var(--gap) var(--gap);
  }

  .panes {
    flex: 1;
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr);
    min-width: 0;
    min-height: 0;
  }

  .panes.both {
    grid-template-columns: minmax(0, var(--share)) var(--gap) minmax(0, 1fr);
  }

  /* The gap between the panes, with a handle that shows when it is needed. */
  .divider {
    position: relative;
    touch-action: none;
    cursor: col-resize;
  }

  .divider::after {
    content: "";
    position: absolute;
    top: calc(50% - 18px);
    left: 2px;
    width: 4px;
    height: 36px;
    border-radius: 2px;
    background: var(--tertiary);
    opacity: 0;
  }

  .divider:hover::after,
  .divider:focus-visible::after {
    opacity: 1;
  }

  .inspector {
    flex: none;
    width: 320px;
    min-height: 0;
    border-radius: var(--panel);
    overflow: hidden;
  }

  .notice {
    position: fixed;
    left: 50%;
    bottom: 20px;
    z-index: 20;
    max-width: min(560px, 90vw);
    transform: translateX(-50%);
    padding: 9px 18px;
    border-radius: 20px;
  }

  .bad {
    background: var(--danger);
    color: var(--content);
  }

  .drop {
    position: fixed;
    inset: 8px;
    z-index: 40;
    display: grid;
    place-items: center;
    border: 3px solid var(--accent);
    border-radius: var(--panel);
    background: color-mix(in srgb, var(--accent) 12%, transparent);
    font-size: 22px;
    font-weight: 700;
    pointer-events: none;
  }
</style>
