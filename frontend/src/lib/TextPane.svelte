<script lang="ts">
  import { tick } from "svelte";
  import type { Anchor } from "./api";
  import CommentBox from "./CommentBox.svelte";
  import { tip } from "./commands.svelte";
  import { editor } from "./editor.svelte";
  import Icon from "./Icon.svelte";
  import { pageInView } from "./near";
  import TextPage from "./TextPage.svelte";
  import { cut, toPoints } from "./text";

  let area: HTMLElement;
  /** The controls float over this much of the upper edge. */
  let top = $state(50);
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
      if (line < 0) area.scrollBy({ top: box.top - view.top - top });
      else if (box.top < view.top + top + 10 || box.bottom > view.bottom - 40)
        area.scrollBy({ top: box.top - view.top - view.height / 2, behavior: "smooth" });
      if (line >= 0) editor.hover = target.spot;
    });
  });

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

  /** Keeps the same text in view while its size changes. */
  async function resize(scale: number) {
    const middle = (area.scrollTop + area.clientHeight / 2) / area.scrollHeight;
    editor.setScale(scale);
    await tick();
    area.scrollTop = middle * area.scrollHeight - area.clientHeight / 2;
  }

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
  <div class="top" bind:offsetHeight={top}>
    <div class="tools">
      <div class="segments capsule glass" role="group" aria-label="Show text as">
        <button aria-pressed={editor.view === "lines"} title={tip("lines")} onclick={() => editor.setView("lines")}>
          Lines
        </button>
        <button aria-pressed={editor.view === "full"} title={tip("full")} onclick={() => editor.setView("full")}>
          Full Text
        </button>
      </div>
      <div class="check capsule glass">
        {#if editor.marks}
          <button
            class="plain"
            aria-label="Previous marked word"
            title={tip("previous")}
            disabled={!editor.doubts.length}
            onclick={() => editor.check(true)}><Icon name="back" size={14} /></button
          >
          <span title="Words without a mark can be wrong too">{editor.doubts.length} to check</span>
          <button
            class="plain"
            aria-label="Next marked word"
            title={tip("next")}
            disabled={!editor.doubts.length}
            onclick={() => editor.check()}><Icon name="next" size={14} /></button
          >
        {/if}
        <select
          aria-label="Marked words"
          title="Marks Words That May Have Been Misread"
          value={editor.marks}
          onchange={(event) => editor.setMarks(Number(event.currentTarget.value))}
        >
          <option value={0}>No Marks</option>
          <option value={1}>Few Marks</option>
          <option value={2}>More Marks</option>
          <option value={3}>Many Marks</option>
        </select>
      </div>
      <div class="size capsule glass" role="group" aria-label="Text size">
        <button class="plain" aria-label="Smaller text" title={tip("smaller")} onclick={() => resize(editor.scale / 1.1)}>
          <Icon name="minus" size={14} />
        </button>
        <button class="plain value" title={tip("normal")} onclick={() => resize(1)}>{Math.round(editor.scale * 100)}%</button>
        <button class="plain" aria-label="Larger text" title={tip("larger")} onclick={() => resize(editor.scale * 1.1)}>
          <Icon name="plus" size={14} />
        </button>
      </div>
    </div>
    {#if editor.checking}
      {@const { checking, fix } = editor}
      {@const others = editor.same - (fix?.saved ? 1 : 0)}
      <form
        class="word glass"
        onsubmit={(event) => {
          event.preventDefault();
          void editor.settle();
        }}
      >
        <button type="button" class="plain where" title="Show This Word Again" onclick={() => editor.showChecked()}>
          {fix ? "Change" : "Is"} <bdi>{checking.text}</bdi>
        </button>
        {fix ? "to" : "right?"}
        <input
          aria-label="Correction"
          title="Type the correction here, or click the word in the text"
          dir="auto"
          spellcheck="false"
          readonly={fix?.saved}
          size={Math.max(8, [...(fix?.text ?? checking.text)].length + 1)}
          value={fix?.text ?? checking.text}
          oninput={(event) => editor.typeFix(event.currentTarget.value)}
        />
        <!-- One button for all three, so that it does not vanish while it is being clicked. -->
        <button class="main" title={tip("settle")}>
          {fix ? (fix.saved ? "Next" : "Apply Fix") : "Yes, Next"}
        </button>
        {#if fix?.alone && fix.text.trim() && others > 0 && (fix.saved || others > 1)}
          <!-- Without the default action, the line that is being changed stays open. -->
          <button
            type="button"
            title="Corrects this word wherever it occurs"
            onmousedown={(event) => event.preventDefault()}
            onclick={() => editor.fixAll()}
          >
            Fix All {others}
          </button>
        {/if}
        {#if !fix?.saved}<button type="button" onclick={() => editor.check()}>Skip</button>{/if}
        <small>Words without a mark can be wrong too.</small>
        <button
          type="button"
          class="plain"
          aria-label="Stop checking"
          onclick={() => {
            editor.checking = null;
            editor.fix = null;
          }}><Icon name="close" size={12} /></button
        >
      </form>
    {/if}
  </div>
  <div class="frame">
    <!-- svelte-ignore a11y_no_static_element_interactions -->
    <div
      class="area"
      data-scroll
      style:--scale={editor.scale}
      style:padding-top="{top}px"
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
    container-type: inline-size;
    position: relative;
    height: 100%;
    min-width: 0;
    border-radius: var(--panel);
    overflow: hidden;
    background: var(--content);
  }

  /* Floats over the text, which scrolls underneath. */
  .top {
    position: absolute;
    inset: 0 0 auto;
    z-index: 4;
    padding: 9px 12px;
    pointer-events: none;
  }

  .top > * {
    pointer-events: auto;
  }

  /* Text fades out below the controls, so that they stay readable. */
  .top::before {
    content: "";
    position: absolute;
    inset: 0 0 -8px;
    background: linear-gradient(var(--content) 35%, transparent);
    opacity: 0.85;
  }

  .tools {
    position: relative;
    display: flex;
    align-items: center;
    gap: 8px;
    white-space: nowrap;
  }

  .segments button {
    background: none;
  }

  .segments button[aria-pressed="true"] {
    background: var(--fill-strong);
    font-weight: 600;
  }

  .check,
  .size {
    display: flex;
    align-items: center;
  }

  .check {
    margin-left: auto;
    color: var(--secondary);
    font-variant-numeric: tabular-nums;
  }

  .check button {
    color: var(--label);
  }

  .check select {
    margin: 0 4px 0 6px;
    min-height: 24px;
    border: 0;
    background: var(--fill);
  }

  .value {
    min-width: 46px;
    font-variant-numeric: tabular-nums;
  }

  /* In a small pane, what the menus offer as well gives way first. */
  @container (max-width: 560px) {
    .size {
      display: none;
    }
  }

  @container (max-width: 430px) {
    .check select {
      display: none;
    }
  }

  @container (max-width: 640px) {
    .word small {
      display: none;
    }
  }

  .word {
    position: relative;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px;
    margin-top: 8px;
    padding: 6px 6px 6px 12px;
    border-radius: 20px;
  }

  .word input {
    max-width: 100%;
  }

  .word input[readonly] {
    border-color: transparent;
    background: none;
  }

  .word .where {
    margin-right: -4px;
  }

  .word bdi {
    padding: 1px 4px;
    border-radius: 4px;
    background: var(--checked);
  }

  .word small {
    flex: 1;
    min-width: 120px;
  }

  .word > button:last-child {
    margin-left: auto;
  }

  .frame {
    position: relative;
    height: 100%;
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
