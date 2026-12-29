<script lang="ts">
  import { onMount } from "svelte";
  import ChatPanel from "./lib/ChatPanel.svelte";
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

  let opening = $state(false);
  let settings = $state(false);
  let exporting = $state(false);
  let dropped = $state<File | null>(null);
  let share = $state(50);
  let panes = $state<HTMLElement>();

  onMount(() => editor.start());

  function add(file: File | null = null) {
    dropped = file;
    opening = true;
  }

  function drag(event: PointerEvent) {
    const bar = event.currentTarget as HTMLElement;
    bar.setPointerCapture(event.pointerId);
    const move = (at: PointerEvent) => {
      const box = panes!.getBoundingClientRect();
      share = Math.min(80, Math.max(20, ((at.clientX - box.left) / box.width) * 100));
    };
    bar.addEventListener("pointermove", move);
    bar.addEventListener("lostpointercapture", () =>
      bar.removeEventListener("pointermove", move), { once: true });
  }

  function key(event: KeyboardEvent) {
    if (!(event.metaKey || event.ctrlKey) || opening || settings || exporting) return;
    const typing = (event.target as HTMLElement).matches("input, textarea");
    const pressed = event.key.toLowerCase();
    if (pressed === "o") {
      event.preventDefault();
      add();
    } else if (!editor.id) {
      return;
    } else if (pressed === "f") {
      event.preventDefault();
      editor.panel = "find";
    } else if (event.code === "Period") {
      event.preventDefault();
      editor.check(event.shiftKey);
    } else if (pressed === "enter" && editor.checking && !typing) {
      event.preventDefault();
      void editor.confirm();
    } else if (pressed === "z" && !typing) {
      event.preventDefault();
      void editor.step(!event.shiftKey);
    }
  }

  const busy = $derived(
    editor.docs.some((d) => d.pages.some((p) => p.status === "queued" || p.status === "running")),
  );
  function toggle(panel: "chat" | "find" | "highlights") {
    editor.panel = editor.panel === panel ? null : panel;
    void editor.loadHighlights();
  }
</script>

<svelte:window
  onkeydown={key}
  ondragover={(event) => event.preventDefault()}
  ondrop={(event) => {
    event.preventDefault();
    const file = event.dataTransfer?.files[0];
    if (file) add(file);
  }}
/>

<div class="app">
  <header>
    <strong>OCRLLM</strong>
    <button class="open" onclick={() => add()}>Open file…</button>
    <span class="name">{editor.doc?.name ?? ""}</span>
    {#if busy}
      <button onclick={() => editor.setPaused(!editor.paused)}>
        {editor.paused ? "Resume reading" : "Pause reading"}
      </button>
    {/if}
    <button disabled={!editor.doc} onclick={() => editor.step(true)}>Undo</button>
    <button disabled={!editor.doc} onclick={() => editor.step(false)}>Redo</button>
    <button disabled={!editor.doc} aria-pressed={editor.panel === "find"} onclick={() => toggle("find")}>
      Find
    </button>
    <button
      disabled={!editor.doc}
      aria-pressed={editor.panel === "highlights"}
      onclick={() => toggle("highlights")}
    >
      Highlights
    </button>
    <button disabled={!editor.doc} aria-pressed={editor.panel === "chat"} onclick={() => toggle("chat")}>
      Chat
    </button>
    <button disabled={!editor.doc} onclick={() => (exporting = true)}>Export</button>
    <button onclick={() => (settings = true)}>Settings</button>
  </header>
  <Tabs />
  {#if !editor.doc}
    <Library add={() => add()} />
  {:else if editor.doc.prepare}
    <Preparing doc={editor.doc} />
  {:else}
    <main class={{ wide: editor.panel }}>
      <Sidebar />
      <div class="panes" bind:this={panes} style:--share="{share}%">
        <ScanPane />
        <!-- svelte-ignore a11y_no_noninteractive_element_interactions, a11y_no_noninteractive_tabindex -->
        <div
          class="divider"
          role="separator"
          aria-label="Width of the scan"
          aria-orientation="vertical"
          aria-valuenow={Math.round(share)}
          tabindex="0"
          onpointerdown={drag}
          onkeydown={(event) => {
            if (event.key === "ArrowLeft") share = Math.max(20, share - 2);
            if (event.key === "ArrowRight") share = Math.min(80, share + 2);
          }}
        ></div>
        <TextPane />
      </div>
      {#if editor.panel === "chat"}<ChatPanel />{:else if editor.panel === "find"}<FindPanel />{:else if editor.panel === "highlights"}<HighlightPanel />{/if}
    </main>
  {/if}
  {#if !editor.connected}
    <div class="notice bad" role="alert">The connection to the backend was lost. Trying again…</div>
  {:else if editor.notice}
    <div class="notice" role="status">{editor.notice}</div>
  {/if}
</div>

{#if settings}<SettingsDialog close={() => (settings = false)} />{/if}
{#if exporting && editor.doc}
  <ExportDialog doc={editor.doc} close={() => (exporting = false)} />
{/if}
{#if opening}<OpenDialog file={dropped} close={() => (opening = false)} />{/if}

<style>
  .app {
    display: grid;
    grid-template-rows: 40px auto minmax(0, 1fr);
    grid-template-columns: minmax(0, 1fr);
    height: 100%;
  }

  header {
    display: flex;
    align-items: center;
    gap: 6px;
    padding: 0 12px;
    background: var(--bar);
    color: #fff;
  }

  strong {
    letter-spacing: 0.02em;
  }

  .name {
    flex: 1;
    min-width: 0;
    text-align: center;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  header button {
    background: transparent;
    border-color: transparent;
    color: #fff;
  }

  header button:hover:not(:disabled) {
    background: var(--side);
  }

  header .open {
    background: var(--green);
  }

  header .open:hover:not(:disabled) {
    background: var(--green-dark);
  }

  header button[aria-pressed="true"] {
    background: var(--green);
  }

  main {
    display: grid;
    grid-template-columns: 200px minmax(0, 1fr);
    grid-template-rows: minmax(0, 1fr);
    min-height: 0;
  }

  main.wide {
    grid-template-columns: 200px minmax(0, 1fr) 340px;
  }

  main > :global(*) {
    min-height: 0;
  }

  .panes {
    display: grid;
    grid-template-columns: minmax(0, var(--share)) 7px minmax(0, 1fr);
  }

  .panes > :global(*) {
    min-height: 0;
  }

  .divider {
    background: var(--rule);
    cursor: col-resize;
    touch-action: none;
  }

  .divider:hover {
    background: var(--green);
  }

  .notice {
    position: fixed;
    left: 50%;
    bottom: 20px;
    transform: translateX(-50%);
    padding: 8px 16px;
    border-radius: 8px;
    background: var(--bar);
    color: #fff;
    box-shadow: 0 4px 16px rgb(27 34 44 / 35%);
  }

  .bad {
    background: var(--danger);
  }
</style>
