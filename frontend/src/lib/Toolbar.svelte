<script lang="ts">
  import { commands, item, tip, type CommandName, type Item } from "./commands.svelte";
  import { editor } from "./editor.svelte";
  import Icon, { type IconName } from "./Icon.svelte";
  import Menu from "./Menu.svelte";

  /** True if the sidebar stands next to the toolbar, below the window's own buttons. */
  let { beside }: { beside: boolean } = $props();
  let menu = $state<{ x: number; y: number; right: boolean } | null>(null);
  const ready = $derived(!!editor.doc && !editor.doc.prepare);
  const busy = $derived(
    editor.docs.some((d) => d.pages.some((p) => p.status === "queued" || p.status === "running")),
  );
  const done = $derived(editor.doc?.pages.filter((p) => p.status === "done").length ?? 0);
  const total = $derived(editor.doc?.pages.length ?? 0);
  /** A desktop window has all commands in its menu bar. A browser has only this menu. */
  const more = $derived.by((): (Item | null)[] => {
    const names: (CommandName | null)[] = [
      "undo", "redo", null,
      "next", "previous", null,
      "sidebar", "both", "scan", "text", null,
      "larger", "smaller", "normal", null,
      ...(busy ? (["pause"] as const) : []),
      "settings",
    ];
    return names.map((name) => name && item(name));
  });
  const panels: [CommandName & ("find" | "highlights" | "chat"), IconName][] = [
    ["find", "find"],
    ["highlights", "highlighter"],
    ["chat", "chat"],
  ];
</script>

<!-- The empty parts move the window, as people expect from a title bar. -->
<header class={{ beside }} data-tauri-drag-region>
  {#if editor.doc}
    <div class="capsule glass">
      <button class="plain" aria-label="All files" title={tip("library")} onclick={commands.library.run}>
        <Icon name="back" />
      </button>
      {#if ready}
        <button
          class="plain"
          aria-label={item("sidebar").title}
          aria-pressed={editor.sidebar && !editor.narrow}
          disabled={editor.narrow}
          title={editor.narrow ? "The window is too narrow for the sidebar" : tip("sidebar")}
          onclick={commands.sidebar.run}><Icon name="sidebar" /></button
        >
      {/if}
    </div>
  {/if}
  <div class="title" data-tauri-drag-region>
    {#if editor.doc}
      <strong title={editor.doc.name}>{editor.doc.name}</strong>
      <small>
        Page {editor.page} of {total}{done < total ? `, ${done} read` : ""}
      </small>
    {:else}
      <strong>All Files</strong>
      <small>{editor.docs.length === 1 ? "1 document" : `${editor.docs.length} documents`}</small>
    {/if}
  </div>
  <div class="capsule glass">
    <button class="plain" aria-label="Open" title={tip("open")} onclick={commands.open.run}>
      <Icon name="plus" />
    </button>
    {#if ready}
      <button class="plain" aria-label="Export" title={tip("export")} onclick={commands.export.run}>
        <Icon name="export" />
      </button>
    {/if}
  </div>
  {#if ready}
    <div class="capsule glass" role="group" aria-label="Panels">
      {#each panels as [name, icon] (name)}
        <button
          class="plain"
          aria-label={item(name).title}
          aria-pressed={editor.panel === name}
          title={tip(name)}
          onclick={() => editor.togglePanel(name)}><Icon name={icon} /></button
        >
      {/each}
    </div>
  {/if}
  <div class="capsule glass">
    <button
      class="plain"
      aria-label="More"
      aria-haspopup="menu"
      title="More"
      onclick={(event) => {
        const box = event.currentTarget.getBoundingClientRect();
        menu = { x: box.right, y: box.bottom + 4, right: true };
      }}><Icon name="more" /></button
    >
  </div>
</header>
{#if menu}<Menu items={more} at={menu} close={() => (menu = null)} />{/if}

<style>
  header {
    display: flex;
    align-items: center;
    gap: 8px;
    flex: none;
    height: 52px;
    padding: 0 10px;
  }

  /* Room for the window's own buttons. */
  :global(.mac-window:not(.full-screen)) header:not(.beside) {
    padding-left: 88px;
  }

  button {
    --control: 32px;
  }

  .title {
    flex: 1;
    min-width: 0;
    padding: 0 6px;
  }

  .title > * {
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    pointer-events: none;
  }

  strong {
    font-weight: 700;
  }
</style>
