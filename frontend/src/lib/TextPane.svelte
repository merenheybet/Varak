<script lang="ts">
  import { tick } from "svelte";
  import type { Anchor } from "./api";
  import CommentBox from "./CommentBox.svelte";
  import { editor } from "./editor.svelte";
  import { pageInView } from "./near";
  import TextPage from "./TextPage.svelte";
  import { toPoints } from "./text";

  let area: HTMLElement;
  let forced = $state<number | null>(null);
  let comment = $state.raw<{ anchor: Anchor; left: number; top: number } | null>(null);

  // Marks the word under the pointer. Done by hand, because a page has hundreds of
  // words and only two of them change.
  $effect(() => {
    const spot = editor.hover;
    if (!spot) return;
    const word = area.querySelector(
      `[data-line="${spot.line}"] [data-word="${spot.word}"]`,
    );
    word?.classList.add("hit");
    return () => word?.classList.remove("hit");
  });

  function hover(event: PointerEvent) {
    const at = event.target as HTMLElement;
    const word = at.closest<HTMLElement>("[data-word]");
    const line = at.closest<HTMLElement>("[data-line]");
    const page = at.closest<HTMLElement>("[data-page]");
    editor.hover =
      word && line && page
        ? {
            page: Number(page.dataset.page),
            line: Number(line.dataset.line),
            word: Number(word.dataset.word),
          }
        : null;
  }

  $effect(() => {
    const target = editor.target;
    if (!target || target.in === "scan") return;
    const { page, line } = target.spot;
    forced = page;
    void editor.load(page).then(async () => {
      await tick();
      if (editor.target !== target) return;
      const found =
        area.querySelector<HTMLElement>(`[data-line="${line}"]`) ??
        area.querySelector<HTMLElement>(`[data-page="${page}"]`);
      if (!found) return;
      const box = found.getBoundingClientRect();
      const view = area.getBoundingClientRect();
      if (line < 0) area.scrollBy({ top: box.top - view.top });
      else if (box.top < view.top + 20 || box.bottom > view.bottom - 40)
        area.scrollBy({ top: box.top - view.top - view.height / 2, behavior: "smooth" });
      if (line >= 0) editor.hover = target.spot;
    });
  });

  // Pages above the view change height when they load. This keeps the text still.
  let heights = new WeakMap<Element, number>();
  $effect(() => {
    void editor.doc?.id;
    const watcher = new ResizeObserver((entries) => {
      const top = area.getBoundingClientRect().top;
      let shift = 0;
      for (const { target } of entries) {
        const box = target.getBoundingClientRect();
        const before = heights.get(target);
        heights.set(target, box.height);
        if (before !== undefined && box.top < top && box.top + before <= top + 40)
          shift += box.height - before;
      }
      if (shift) area.scrollTop += shift;
    });
    void tick().then(() => {
      for (const page of area.querySelectorAll("[data-page]")) watcher.observe(page);
    });
    return () => watcher.disconnect();
  });

  let waiting = false;
  function scrolled() {
    comment = null;
    if (waiting) return;
    waiting = true;
    requestAnimationFrame(() => {
      waiting = false;
      if (area.matches(":hover")) editor.look(pageInView(area));
    });
  }

  /** Offers a comment when text inside one line has been selected. */
  function selected() {
    const selection = getSelection();
    comment = null;
    if (!selection || selection.isCollapsed || !selection.rangeCount) return;
    const range = selection.getRangeAt(0);
    const holderOf = (node: Node) =>
      (node instanceof Element ? node : node.parentElement)?.closest<HTMLElement>(
        "[data-line]",
      );
    const holder = holderOf(range.startContainer);
    if (!holder || !area.contains(holder)) return;
    if (holderOf(range.endContainer) !== holder)
      return editor.say("For a comment, select text within one line");
    const id = Number(holder.dataset.line);
    const line = [...editor.pages.values()]
      .flatMap((page) => page.lines)
      .find((l) => l.id === id);
    if (!line) return;
    const before = document.createRange();
    before.selectNodeContents(holder);
    before.setEnd(range.startContainer, range.startOffset);
    // Spaces at the ends come along easily when dragging, but are never meant.
    const raw = range.toString();
    const found = raw.trim();
    if (!found) return;
    const units = before.toString().length + raw.length - raw.trimStart().length;
    const start = toPoints(line.text, units);
    const box = range.getBoundingClientRect();
    const view = area.getBoundingClientRect();
    comment = {
      anchor: { line: id, start, end: start + [...found].length, found },
      left: Math.max(8, Math.min(box.left - view.left, view.width - 340)),
      top: box.bottom - view.top + 6,
    };
  }
</script>

<section aria-label="Text">
  <div class="tools" role="group" aria-label="View">
    <button aria-pressed={editor.view === "lines"} onclick={() => editor.setView("lines")}>
      Lines
    </button>
    <button aria-pressed={editor.view === "full"} onclick={() => editor.setView("full")}>
      Full text
    </button>
    <span>{editor.view === "lines" ? "Click a line to correct it" : "Select text to ask for a change"}</span>
  </div>
  <div class="frame">
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div
      class="area"
      data-scroll
      bind:this={area}
      onscroll={scrolled}
      onpointerover={hover}
      onpointerleave={() => (editor.hover = null)}
      onpointerup={() => setTimeout(selected)}
    >
      {#if editor.doc}
        {#key editor.doc.id}
          {#each editor.doc.pages as info (info.number)}
            <TextPage {info} doc={editor.doc.id} forced={forced === info.number} />
          {/each}
        {/key}
      {/if}
    </div>
    {#if comment}
      {#key comment}
        <CommentBox {...comment} close={() => (comment = null)} />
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
    background: var(--paper);
  }

  .tools {
    display: flex;
    align-items: center;
    height: 36px;
    padding: 0 12px;
    border-bottom: 1px solid var(--rule);
  }

  .tools button {
    padding: 2px 14px;
    border-color: var(--green);
    color: var(--green);
  }

  .tools button:first-child {
    border-radius: 999px 0 0 999px;
  }

  .tools button:nth-child(2) {
    border-radius: 0 999px 999px 0;
    border-left: 0;
  }

  .tools button[aria-pressed="true"] {
    background: var(--green);
    color: #fff;
  }

  .tools span {
    margin-left: auto;
    color: var(--muted);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .frame {
    position: relative;
    flex: 1;
    min-height: 0;
  }

  .area {
    position: relative;
    height: 100%;
    overflow-y: auto;
    overflow-anchor: none;
  }
</style>
