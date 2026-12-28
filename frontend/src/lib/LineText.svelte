<script lang="ts">
  import type { Line } from "./api";
  import { editor } from "./editor.svelte";
  import { piecesOf } from "./text";

  let {
    line,
    dropHyphen = false,
    start = 0,
    end = Infinity,
  }: {
    line: Line;
    dropHyphen?: boolean;
    /** Only this part of the line, for table cells. Counted in code points. */
    start?: number;
    end?: number;
  } = $props();

  const pieces = $derived.by(() => {
    const all = piecesOf(line, start, end);
    const last = all[all.length - 1];
    if (dropHyphen && last) last.text = last.text.slice(0, -1);
    return all;
  });
</script>

<!-- On one line of code, or the browser would add spaces between words. -->
<span data-line={line.id} data-start={start} class={{ edited: line.edited }}
  >{#each pieces as piece, index (index)}{#if piece.word < 0}{piece.text}{:else}<span
        data-word={piece.word}
        class={{ doubt: editor.marked(line.words[piece.word]?.doubt ?? 0) }}>{piece.text}</span
      >{/if}{/each}</span
>

<style>
  .edited {
    text-decoration: underline;
    text-decoration-color: var(--edited);
    text-decoration-thickness: 1px;
    text-underline-offset: 4px;
  }

  /* A dotted line as well, so that it does not depend on seeing colours. */
  .doubt {
    background: var(--doubt);
    border-bottom: 2px dotted var(--doubt-line);
    border-radius: 2px;
  }

  span :global(.hit),
  span[data-word]:global(.hit) {
    background: var(--hover);
    border-radius: 3px;
    box-shadow: 0 0 0 2px var(--hover);
  }
</style>
