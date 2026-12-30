<script lang="ts">
  import type { Line } from "./api";
  import { editor } from "./editor.svelte";
  import { piecesOf, shadesOf, type Piece } from "./text";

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

  /** The word that is being checked, if it is in this line. */
  const checked = $derived(editor.checking?.line === line.id ? editor.checking.word : -1);

  const pieces = $derived.by(() => {
    const all = piecesOf(line, start, end);
    const last = all[all.length - 1];
    if (dropHyphen && last) last.text = last.text.slice(0, -1);
    return all;
  });
</script>

<!-- On one line of code, or the browser would add spaces between words. -->
<span data-line={line.id} data-start={start} class={{ edited: line.edited }}
  title={line.edited && line.original !== line.text ? `Read as: ${line.original}` : null}
  >{#each pieces as piece, index (index)}{#if piece.word < 0}{@render shaded(piece)}{:else}<span
        data-word={piece.word}
        class={{
          doubt: editor.marked(line.words[piece.word]?.doubt ?? 0),
          checked: checked === piece.word,
        }}
        >{@render shaded(piece)}</span
      >{/if}{/each}</span
>

{#snippet shaded(piece: Piece)}{#each shadesOf(piece, line.highlights) as shade, index (index)}{#if shade.color}<mark
        class={[shade.color, shade.note && "noted"]}
        title={shade.note || null}>{shade.text}</mark
      >{:else}{shade.text}{/if}{/each}{/snippet}

<style>
  mark {
    border-radius: 3px;
    background: var(--shade);
    color: inherit;
  }

  /* A note can be read by pointing at it, or in the highlights panel. */
  .noted {
    border-bottom: 2px solid var(--edited);
  }

  .edited {
    text-decoration: underline;
    text-decoration-color: var(--edited);
    text-decoration-thickness: 1px;
    text-underline-offset: 4px;
  }

  /* Only a line, because a coloured background means a highlight. */
  .doubt {
    border-bottom: 2px dotted var(--doubt-line);
  }

  span :global(.hit),
  span[data-word]:global(.hit) {
    background: var(--pointer);
    border-radius: 3px;
    /* A thin frame, because a yellow accent alone would look like a highlight. */
    box-shadow: 0 0 0 1.5px var(--accent-ink);
  }

  /* After the one above, so that it stays when the pointer is on this word. */
  span[data-word].checked,
  span[data-word].checked:global(.hit) {
    background: var(--checked);
    border-radius: 3px;
    box-shadow: 0 0 0 2px var(--checked-line);
  }

  .checked mark {
    background: none;
  }
</style>
