<script lang="ts">
  import { tick } from "svelte";
  import { editor } from "./editor.svelte";
  import Icon from "./Icon.svelte";
  import { pageInView } from "./near";
  import ScanPage from "./ScanPage.svelte";
  import { boxOf } from "./text";

  let area: HTMLElement;
  let room = $state(600);
  let zoom = $state(1);
  const width = $derived(Math.max(200, (room - 32) * zoom));

  let waiting = false;
  function scrolled() {
    if (waiting) return;
    waiting = true;
    requestAnimationFrame(() => {
      waiting = false;
      editor.look(pageInView(area));
    });
  }

  async function setZoom(next: number) {
    // Keeps the same part of the page in view.
    const middle = (area.scrollTop + area.clientHeight / 2) / area.scrollHeight;
    zoom = Math.min(4, Math.max(0.4, next));
    await tick();
    area.scrollTop = middle * area.scrollHeight - area.clientHeight / 2;
  }

  $effect(() => {
    const target = editor.target;
    if (!target || target.in === "text") return;
    const { page, line, word } = target.spot;
    void editor.load(page).then(() => {
      const sheet = area.querySelector<HTMLElement>(`[data-page="${page}"]`);
      if (!sheet || editor.target !== target) return;
      const found = editor.pages.get(page)?.lines.find((l) => l.id === line);
      if (!found) {
        area.scrollTo({ top: sheet.offsetTop - 12 });
        return;
      }
      const box = boxOf((found.words[word] ?? found).polygon);
      const top = sheet.offsetTop + box.top * sheet.offsetHeight;
      const left = sheet.offsetLeft + box.left * sheet.offsetWidth;
      const seen =
        top > area.scrollTop + 30 && top < area.scrollTop + area.clientHeight - 60;
      if (!seen)
        area.scrollTo({ top: top - area.clientHeight / 2, behavior: "smooth" });
      if (left < area.scrollLeft || left > area.scrollLeft + area.clientWidth - 80)
        area.scrollTo({ left: left - area.clientWidth / 2 });
      editor.hover = target.spot;
    });
  });
</script>

<section aria-label="Scan">
  <div class="tools">
    <h2>Scan</h2>
    <button class="plain" onclick={() => setZoom(zoom / 1.25)} aria-label="Zoom out" title="Zoom Out">
      <Icon name="minus" size={14} />
    </button>
    <button class="plain value" onclick={() => setZoom(1)} title="Fit to Width">
      {Math.round(zoom * 100)}%
    </button>
    <button class="plain" onclick={() => setZoom(zoom * 1.25)} aria-label="Zoom in" title="Zoom In">
      <Icon name="plus" size={14} />
    </button>
  </div>
  <div class="area" data-scroll bind:this={area} bind:clientWidth={room} onscroll={scrolled}>
    {#if editor.doc}
      {#key editor.doc.id}
        {#each editor.doc.pages as info (info.number)}
          <ScanPage {info} doc={editor.doc.id} {width} />
        {/each}
      {/key}
    {/if}
  </div>
</section>

<style>
  section {
    display: flex;
    flex-direction: column;
    height: 100%;
    min-width: 0;
  }

  .tools {
    flex: none;
    display: flex;
    align-items: center;
    height: 36px;
    padding: 0 8px 0 14px;
    border-bottom: 1px solid var(--separator);
  }

  h2 {
    flex: 1;
    font-size: 11px;
    line-height: 14px;
    color: var(--secondary);
  }

  .value {
    min-width: 48px;
    font-variant-numeric: tabular-nums;
  }

  .area {
    position: relative;
    flex: 1;
    overflow: auto;
    padding: 14px 16px;
    background: var(--desk);
  }
</style>
