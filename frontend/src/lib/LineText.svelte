<script lang="ts">
  import type { Line } from "./api";
  import { piecesOf } from "./text";

  let { line, dropHyphen = false }: { line: Line; dropHyphen?: boolean } = $props();

  const pieces = $derived.by(() => {
    const all = piecesOf(line);
    const last = all[all.length - 1];
    if (dropHyphen && last) last.text = last.text.slice(0, -1);
    return all;
  });
</script>

<!-- On one line of code, or the browser would add spaces between words. -->
<span data-line={line.id} class={{ edited: line.edited }}
  >{#each pieces as piece, index (index)}{#if piece.word < 0}{piece.text}{:else}<span
        data-word={piece.word}>{piece.text}</span
      >{/if}{/each}</span
>

<style>
  .edited {
    text-decoration: underline;
    text-decoration-color: var(--edited);
    text-decoration-thickness: 1px;
    text-underline-offset: 4px;
  }

  span :global(.hit),
  span[data-word]:global(.hit) {
    background: var(--hover);
    border-radius: 3px;
    box-shadow: 0 0 0 2px var(--hover);
  }
</style>
