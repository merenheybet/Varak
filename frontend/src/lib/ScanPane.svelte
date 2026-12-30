<script lang="ts">
  import { tick } from "svelte";
  import { editor } from "./editor.svelte";
  import { pageInView } from "./near";
  import ScanPage from "./ScanPage.svelte";
  import { boxOf } from "./text";

  let area: HTMLElement;
  let room = $state(600);
  const width = $derived(Math.max(200, (room - 16) * editor.zoom));

  let waiting = false;
  function scrolled() {
    if (waiting) return;
    waiting = true;
    requestAnimationFrame(() => {
      waiting = false;
      editor.look(pageInView(area));
    });
  }

  // Keeps the same part of the page in view when the size changes.
  let before = editor.zoom;
  $effect.pre(() => {
    const now = editor.zoom;
    if (now === before || !area) return;
    before = now;
    const middle = (area.scrollTop + area.clientHeight / 2) / area.scrollHeight;
    void tick().then(() => (area.scrollTop = middle * area.scrollHeight - area.clientHeight / 2));
  });

  /** Two fingers on a trackpad arrive as a wheel with the Control key. */
  function wheel(node: HTMLElement) {
    const turn = (event: WheelEvent) => {
      if (!event.ctrlKey) return;
      event.preventDefault();
      editor.setZoom(editor.zoom * Math.exp(-Math.max(-40, Math.min(40, event.deltaY)) / 120));
    };
    // Added by hand, because it has to be able to stop the page from scrolling.
    node.addEventListener("wheel", turn, { passive: false });
    return () => node.removeEventListener("wheel", turn);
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
        area.scrollTo({ top: sheet.offsetTop - 6 });
        return;
      }
      const box = boxOf((found.words[word] ?? found).polygon);
      const top = sheet.offsetTop + box.top * sheet.offsetHeight;
      const left = sheet.offsetLeft + box.left * sheet.offsetWidth;
      const seen =
        top > area.scrollTop + 20 && top < area.scrollTop + area.clientHeight - 60;
      if (!seen)
        area.scrollTo({ top: top - area.clientHeight / 2, behavior: "smooth" });
      if (left < area.scrollLeft || left > area.scrollLeft + area.clientWidth - 80)
        area.scrollTo({ left: left - area.clientWidth / 2 });
      editor.hover = target.spot;
    });
  });
</script>

<section aria-label="Scan">
  <div class="area" data-scroll {@attach wheel} bind:this={area} bind:clientWidth={room} onscroll={scrolled}>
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
    height: 100%;
    min-width: 0;
    border-radius: 0 0 var(--sheet) var(--sheet);
    overflow: hidden;
  }

  .area {
    position: relative;
    height: 100%;
    overflow: auto;
    padding: 4px 8px 14px;
  }
</style>
