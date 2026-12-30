<script lang="ts">
  import { tick } from "svelte";
  import type { Anchor } from "./api";
  import CommentBox from "./CommentBox.svelte";
  import { editor } from "./editor.svelte";
  import { pageInView } from "./near";
  import TextPage from "./TextPage.svelte";
  import { cut, toPoints } from "./text";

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
      if (line < 0) {
        area.scrollBy({ top: box.top - view.top });
        void hold(found, target);
      }
      else if (box.top < view.top + 20 || box.bottom > view.bottom - 40)
        area.scrollBy({ top: box.top - view.top - view.height / 2, behavior: "smooth" });
      if (line >= 0) editor.hover = target.spot;
    });
  });

  /** Pages above can still change their height while they load, so this looks again. */
  async function hold(page: HTMLElement, target: typeof editor.target) {
    let moved = false;
    const stop = () => (moved = true);
    // As soon as the user scrolls, the place is theirs.
    for (const name of ["wheel", "pointerdown", "keydown"]) area.addEventListener(name, stop, { once: true });
    for (const pause of [60, 140, 300, 500]) {
      await new Promise((done) => setTimeout(done, pause));
      if (moved || !area || editor.target !== target || !page.isConnected) return;
      const off = page.getBoundingClientRect().top - area.getBoundingClientRect().top;
      if (Math.abs(off) > 1) area.scrollBy({ top: off });
    }
  }

  // Pages above the view change height when they load. This keeps the text still.
  let heights = new WeakMap<Element, number>();
  $effect(() => {
    void editor.doc?.id;
    const watcher = new ResizeObserver((entries) => {
      const edge = area.getBoundingClientRect().top;
      let shift = 0;
      for (const { target } of entries) {
        const box = target.getBoundingClientRect();
        const before = heights.get(target);
        heights.set(target, box.height);
        if (before !== undefined && box.top < edge && box.top + before <= edge + 40)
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

  // Keeps the same text in view when its size changes.
  let before = editor.scale;
  $effect.pre(() => {
    const now = editor.scale;
    if (now === before || !area) return;
    before = now;
    const middle = (area.scrollTop + area.clientHeight / 2) / area.scrollHeight;
    void tick().then(() => (area.scrollTop = middle * area.scrollHeight - area.clientHeight / 2));
  });

  function offer(anchor: Anchor, box: DOMRect) {
    const view = area.getBoundingClientRect();
    editor.selection = anchor;
    comment = {
      anchor,
      left: Math.max(8, Math.min(box.left - view.left, view.width - 340)),
      top: box.bottom - view.top + 6,
    };
  }

  /** The same while a line is being corrected, where the selection is inside a field. */
  function selectedIn(field: HTMLTextAreaElement): boolean {
    const line = lineOf(Number(field.dataset.edits));
    const { selectionStart: from, selectionEnd: to, value } = field;
    const raw = value.slice(from, to);
    // Places are counted in the saved text, so an unsaved change has to be saved first.
    if (!line || value !== line.text || !raw.trim()) return false;
    const found = raw.trim();
    const start = toPoints(value, from + raw.length - raw.trimStart().length);
    offer(
      { line: line.id, start, end: start + [...found].length, found },
      field.getBoundingClientRect(),
    );
    return true;
  }

  const lineOf = (id: number) =>
    [...editor.pages.values()].flatMap((page) => page.lines).find((l) => l.id === id);

  /** Offers a comment when text inside one line has been selected. */
  function selected() {
    comment = null;
    editor.selection = null;
    const field = document.activeElement;
    if (field instanceof HTMLTextAreaElement && field.dataset.edits)
      return void selectedIn(field);
    const selection = getSelection();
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
    const line = lineOf(id);
    if (!line) return;
    const before = document.createRange();
    before.selectNodeContents(holder);
    before.setEnd(range.startContainer, range.startOffset);
    // Spaces at the ends come along easily when dragging, but are never meant.
    const raw = range.toString();
    const found = raw.trim();
    if (!found) return;
    const units = before.toString().length + raw.length - raw.trimStart().length;
    // A table cell shows only a part of its line.
    const start = Number(holder.dataset.start) + toPoints(cut(line.text, Number(holder.dataset.start), Infinity), units);
    offer({ line: id, start, end: start + [...found].length, found }, range.getBoundingClientRect());
  }
</script>

<section aria-label="Text">
  <div class="frame">
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div
      class="area"
      data-scroll
      style:--scale={editor.scale}
      bind:this={area}
      onscroll={scrolled}
      onpointerover={hover}
      onpointerleave={() => (editor.hover = null)}
      onpointerup={() => setTimeout(selected)}
      onkeyup={(event) => event.shiftKey && event.key.startsWith("Arrow") && selected()}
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
    height: 100%;
    min-width: 0;
    padding: 4px 4px 0;
  }

  /* One long sheet of paper */
  .frame {
    position: relative;
    height: 100%;
    border-radius: var(--sheet);
    overflow: hidden;
    background: var(--content);
    box-shadow:
      0 0 0 1px var(--separator),
      0 4px 16px rgb(20 24 40 / 8%);
  }

  .area {
    position: relative;
    height: 100%;
    overflow-y: auto;
    overflow-anchor: none;
    user-select: text;
    -webkit-user-select: text;
  }
</style>
