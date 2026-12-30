<script lang="ts">
  import { onMount } from "svelte";
  import Alert from "./lib/Alert.svelte";
  import ChatPanel from "./lib/ChatPanel.svelte";
  import { menus, press, run } from "./lib/commands.svelte";
  import Dock from "./lib/Dock.svelte";
  import { editor } from "./lib/editor.svelte";
  import ExportDialog from "./lib/ExportDialog.svelte";
  import Films from "./lib/Films.svelte";
  import FindPanel from "./lib/FindPanel.svelte";
  import Header from "./lib/Header.svelte";
  import HighlightPanel from "./lib/HighlightPanel.svelte";
  import Icon from "./lib/Icon.svelte";
  import OpenDialog from "./lib/OpenDialog.svelte";
  import Preparing from "./lib/Preparing.svelte";
  import ScanPane from "./lib/ScanPane.svelte";
  import SettingsDialog from "./lib/SettingsDialog.svelte";
  import Shelf from "./lib/Shelf.svelte";
  import TextPane from "./lib/TextPane.svelte";

  let dropped = $state<File | null>(null);
  let dragging = $state(false);
  let share = $state(50);
  let panes = $state<HTMLElement>();
  let width = $state(innerWidth);
  const titles = { find: "Find and Replace", highlights: "Highlights", chat: "Chat" };
  // Below this, the page strip would leave too little room for scan and text.
  $effect(() => {
    editor.narrow = width < (editor.panel ? 1080 : 780);
  });

  onMount(() => {
    // The window around the app can have a menu bar, which sends its commands here.
    const command = (event: Event) => run((event as CustomEvent<string>).detail);
    addEventListener("ocrllm-command", command);
    // A file that was given to the app from outside, such as from the Finder.
    const given = (event: Event) => {
      dropped = (event as CustomEvent<File>).detail;
      editor.sheet = "open";
    };
    addEventListener("ocrllm-file", given);
    // Before the window closes, a line that is still being typed in is saved.
    const shell = (window as { OCRLLM?: { finish?: () => Promise<void> } }).OCRLLM;
    if (shell)
      shell.finish = async () => {
        (document.activeElement as HTMLElement | null)?.blur();
        await editor.finish();
      };
    const stop = editor.start();
    return () => {
      stop();
      removeEventListener("ocrllm-command", command);
      removeEventListener("ocrllm-file", given);
    };
  });

  // The menu bar is made from the same list as everything else.
  $effect(() => {
    const shell = (window as { OCRLLM?: { menu?: (menus: unknown) => void } }).OCRLLM;
    shell?.menu?.(menus());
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
    bar.addEventListener("lostpointercapture", () => bar.removeEventListener("pointermove", move), {
      once: true,
    });
  }

  const hasFiles = (event: DragEvent) => !!event.dataTransfer?.types.includes("Files");
</script>

<!-- The command line version can add files while this window is open. -->
<svelte:window
  onfocus={() => void editor.refresh()}
  bind:innerWidth={width}
  onkeydown={press}
  oncontextmenu={(event) => {
    // The menu of a browser only helps where there is text to copy or to paste.
    const at = event.target as HTMLElement;
    if (!at.closest("input, textarea") && getSelection()?.isCollapsed !== false) event.preventDefault();
  }}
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
  <Header />
  {#if !editor.doc}
    <Shelf />
  {:else if editor.doc.prepare}
    <Preparing doc={editor.doc} />
  {:else}
    <main>
      {#if editor.sidebar && !editor.narrow}<Films />{/if}
      <div class="stage">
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
        <Dock />
      </div>
      {#if editor.panel}
        <div class="drawer">
          <header>
            <h2>{titles[editor.panel]}</h2>
            <button class="plain" aria-label="Close" title="Close" onclick={() => (editor.panel = null)}><Icon name="close" size={14} /></button>
          </header>
          {#if editor.panel === "chat"}<ChatPanel />
          {:else if editor.panel === "find"}<FindPanel />
          {:else}<HighlightPanel />{/if}
        </div>
      {/if}
    </main>
  {/if}
  {#if !editor.connected}
    <div class="notice bad" role="alert">The connection to the backend was lost. Trying again…</div>
  {:else if editor.notice}
    <div class="notice float" role="status">
      <span>{editor.notice}</span>
      {#if editor.offer}
        <button
          class="main"
          onclick={() => {
            const { run } = editor.offer!;
            editor.notice = null;
            run();
          }}>{editor.offer.title}</button
        >
        <button class="plain" aria-label="No, thank you" title="No, Thank You" onclick={() => (editor.notice = null)}><Icon name="close" size={12} /></button>
      {/if}
    </div>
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
    flex-direction: column;
    height: 100%;
  }

  main {
    flex: 1;
    display: flex;
    min-height: 0;
  }

  .stage {
    container: stage / inline-size;
    flex: 1;
    display: flex;
    flex-direction: column;
    min-width: 0;
  }

  .panes {
    flex: 1;
    display: grid;
    grid-template-columns: minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr);
    min-height: 0;
    padding: 0 8px 12px;
  }

  .panes.both {
    grid-template-columns: minmax(0, var(--share)) 10px minmax(0, 1fr);
  }

  /* A single sheet is easier to read if it is not as wide as the window. */
  .panes.text {
    grid-template-columns: minmax(0, 980px);
    justify-content: center;
  }

  /* The gap between the sheets, with a handle that shows when it is needed. */
  .divider {
    position: relative;
    touch-action: none;
    cursor: col-resize;
  }

  .divider::after {
    content: "";
    position: absolute;
    top: calc(50% - 20px);
    left: 3px;
    width: 4px;
    height: 40px;
    border-radius: 2px;
    background: var(--tertiary);
    opacity: 0;
    transition: opacity 120ms;
  }

  .divider:hover::after,
  .divider:focus-visible::after {
    opacity: 1;
  }

  .drawer {
    flex: none;
    display: flex;
    flex-direction: column;
    width: 330px;
    min-height: 0;
    margin: 4px 12px 12px 0;
    border-radius: var(--sheet);
    overflow: hidden;
    background: var(--content);
    box-shadow:
      0 0 0 1px var(--separator),
      0 4px 16px rgb(20 24 40 / 8%);
  }

  .drawer > header {
    flex: none;
    display: flex;
    align-items: center;
    padding: 10px 8px 4px 18px;
  }

  h2 {
    flex: 1;
  }

  .drawer > :global(aside) {
    flex: 1;
    height: auto;
    min-height: 0;
  }

  .notice {
    position: fixed;
    left: 50%;
    top: 60px;
    z-index: 20;
    display: flex;
    align-items: center;
    gap: 10px;
    max-width: min(640px, 90vw);
    transform: translateX(-50%);
    padding: 10px 18px;
    animation: drop 180ms ease-out;
  }

  @keyframes drop {
    from {
      opacity: 0;
      transform: translate(-50%, -10px);
    }
  }

  .bad {
    border-radius: var(--sheet);
    background: var(--danger);
    color: var(--content);
  }

  .drop {
    position: fixed;
    inset: 10px;
    z-index: 40;
    display: grid;
    place-items: center;
    border: 3px dashed var(--accent-ink);
    border-radius: 20px;
    background: var(--accent-soft);
    font-size: 24px;
    font-weight: 700;
    pointer-events: none;
  }
</style>
