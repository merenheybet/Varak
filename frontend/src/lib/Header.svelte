<script lang="ts">
  import { commands, item, tip, type CommandName, type Item } from "./commands.svelte";
  import { editor } from "./editor.svelte";
  import Icon, { type IconName } from "./Icon.svelte";
  import Menu from "./Menu.svelte";

  const shell = (window as { OCRLLM?: { window?: (what: "minimize" | "maximize" | "close") => void } }).OCRLLM;
  let menu = $state<{ x: number; y: number; right: boolean } | null>(null);
  const ready = $derived(!!editor.doc && !editor.doc.prepare);
  const part = (id: string) => {
    const pages = editor.docs.find((d) => d.id === id)?.pages ?? [];
    return pages.length ? pages.filter((p) => p.status === "done").length / pages.length : 1;
  };
  const waiting = $derived(
    editor.docs.reduce(
      (sum, d) => sum + d.pages.filter((p) => p.status === "queued" || p.status === "running").length,
      0,
    ),
  );
  const failed = $derived(editor.doc?.pages.some((p) => p.status === "failed" || p.status === "cancelled"));

  const more = $derived.by((): (Item | null)[] => {
    const names: (CommandName | null)[] = [
      "open", "export", ...(failed ? (["readFailed"] as const) : []), null,
      "sidebar", "pictures", null,
      "next", "previous", null,
      "gentle",
      "settings",
    ];
    return names.map((name) => name && item(name));
  });
  const panels: [CommandName & ("find" | "highlights" | "chat"), IconName, string][] = [
    ["find", "find", "Find"],
    ["highlights", "highlighter", "Highlights"],
    ["chat", "chat", "Chat"],
  ];
</script>

<!-- The empty parts move the window. -->
<header data-drag>
  <button
    class="plain shelf"
    aria-label="All files"
    aria-current={editor.id ? undefined : "page"}
    title={tip("library")}
    onclick={commands.library.run}><Icon name="shelf" /></button
  >
  <div class="tabs" role="tablist" aria-label="Open documents" data-drag>
    {#each editor.tabs as id (id)}
      {@const name = editor.docs.find((d) => d.id === id)?.name ?? "…"}
      <div class={["tab", id === editor.id && "active"]}>
        <button
          class="plain name"
          role="tab"
          aria-selected={id === editor.id}
          title={name}
          onclick={() => editor.open(id)}
          onauxclick={(event) => event.button === 1 && editor.close(id)}><span>{name}</span></button
        >
        <button class="plain close" aria-label="Close {name}" title="Close" onclick={() => editor.close(id)}>
          <Icon name="close" size={12} />
        </button>
        {#if part(id) < 1}<i style:width="{part(id) * 100}%"></i>{/if}
      </div>
    {/each}
    <button class="plain" aria-label="Open" title={tip("open")} onclick={commands.open.run}><Icon name="plus" /></button>
  </div>
  {#if waiting}
    <button class="reading" title={item("pause").title} onclick={commands.pause.run}>
      <Icon name={editor.paused ? "play" : "pause"} size={14} />
      {editor.paused ? "Paused" : "Reading"}, {waiting}
      {waiting === 1 ? "page" : "pages"} left
    </button>
  {/if}
  {#if ready}
    <div class="group">
      <button class="plain" aria-label="Undo" title={tip("undo")} onclick={commands.undo.run}><Icon name="undo" /></button>
      <button class="plain" aria-label="Redo" title={tip("redo")} onclick={commands.redo.run}><Icon name="redo" /></button>
    </div>
    <div class="group" role="group" aria-label="Panels">
      {#each panels as [name, icon, title] (name)}
        <button
          class="plain"
          aria-label={title}
          aria-pressed={editor.panel === name}
          title={tip(name)}
          onclick={() => editor.togglePanel(name)}><Icon name={icon} /></button
        >
      {/each}
    </div>
  {/if}
  <button
    class="plain"
    aria-label="More"
    aria-haspopup="menu"
    title="More"
    onclick={(event) => {
      const box = event.currentTarget.getBoundingClientRect();
      menu = { x: box.right, y: box.bottom + 6, right: true };
    }}><Icon name="more" /></button
  >
</header>
{#if shell?.window}
  <!-- Windows leaves these to a window that fills its whole frame. -->
  <div class="frame">
    {#each [["minimize", "Minimize", "M3.500 9h11"], ["maximize", "Maximize", "M4 4h10v10H4z"], ["close", "Close", "M4 4l10 10M14 4 4 14"]] as const as [what, title, shape] (what)}
      <button class={["plain", what]} aria-label={title} {title} tabindex="-1" onclick={() => shell.window!(what)}>
        <svg width="16" height="16" viewBox="0 0 18 18" fill="none" stroke="currentColor" stroke-width="1.1" aria-hidden="true"><path d={shape} /></svg>
      </button>
    {/each}
  </div>
{/if}
{#if menu}<Menu items={more} at={menu} close={() => (menu = null)} />{/if}

<style>
  header {
    flex: none;
    display: flex;
    align-items: center;
    gap: 10px;
    height: 52px;
    padding: 0 12px;
  }

  /* Room for the buttons of the window: on the left on a Mac, on the right on Windows. */
  :global(.on-mac:not(.full-screen)) header {
    padding-left: 88px;
  }

  :global(.on-windows) header {
    padding-right: 146px;
  }

  .frame {
    position: fixed;
    top: 0;
    right: 0;
    z-index: 3;
    display: flex;
  }

  .frame button {
    width: 46px;
    min-height: 34px;
    border-radius: 0;
  }

  .frame .close:hover:not(:disabled) {
    opacity: 1;
    background: #c42b1c;
    color: #fff;
  }

  .frame .close {
    opacity: 1;
  }

  .shelf[aria-current] {
    background: var(--raised);
  }

  .tabs {
    flex: 1;
    display: flex;
    align-items: center;
    gap: 4px;
    min-width: 0;
    height: 100%;
    overflow-x: auto;
    scrollbar-width: none;
  }

  .tab {
    position: relative;
    flex: 0 1 220px;
    display: flex;
    align-items: center;
    min-width: 90px;
    height: 34px;
    padding-right: 3px;
    border-radius: 10px;
    overflow: hidden;
    color: var(--secondary);
  }

  .tab:hover {
    background: var(--fill);
  }

  .active,
  .active:hover {
    background: var(--raised);
    color: var(--label);
    box-shadow: 0 1px 3px rgb(20 24 40 / 12%);
  }

  .name,
  .name:hover:not(:disabled) {
    flex: 1;
    justify-content: flex-start;
    min-width: 0;
    padding: 0 0 0 12px;
    background: none;
  }

  span {
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .close {
    min-width: 24px;
    min-height: 24px;
    padding: 0;
    opacity: 0;
  }

  .tab:hover .close,
  .active .close,
  .close:focus-visible {
    opacity: 0.7;
  }

  /* How much of the document has been read. */
  i {
    position: absolute;
    left: 0;
    bottom: 0;
    height: 2px;
    background: var(--accent);
  }

  .reading {
    font-variant-numeric: tabular-nums;
    color: var(--secondary);
  }

  .group {
    display: flex;
    gap: 2px;
  }

  @media (max-width: 900px) {
    .reading {
      display: none;
    }
  }
</style>
