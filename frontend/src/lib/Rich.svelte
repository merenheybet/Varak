<script lang="ts">
  import { editor } from "./editor.svelte";
  import { blocks, type Piece } from "./rich";

  let { text }: { text: string } = $props();

  const last = $derived(editor.doc?.pages.length ?? 0);
</script>

{#snippet inline(parts: Piece[])}
  {#each parts as part, index (index)}{#if part.page && part.page <= last}<button
        onclick={() => editor.goTo(part.page!)}>{part.text}</button
      >{:else if part.bold}<strong>{part.text}</strong>{:else}{part.text}{/if}{/each}
{/snippet}

{#each blocks(text) as block, index (index)}
  {#if block.kind === "text"}
    <p dir="auto">{@render inline(block.pieces)}</p>
  {:else}
    <svelte:element this={block.ordered ? "ol" : "ul"}>
      {#each block.items as item, place (place)}
        <li dir="auto" style:margin-inline-start="{item.level * 14}px">
          {@render inline(item.pieces)}
        </li>
      {/each}
    </svelte:element>
  {/if}
{/each}

<style>
  p {
    margin: 0 0 10px;
    line-height: 1.5;
    overflow-wrap: anywhere;
  }

  ul,
  ol {
    margin: 0 0 10px;
    padding-inline-start: 20px;
    line-height: 1.5;
  }

  li {
    margin-bottom: 4px;
    overflow-wrap: anywhere;
  }

  button {
    border: 0;
    background: none;
    padding: 0;
    color: var(--edited);
    text-decoration: underline;
    border-radius: 2px;
  }
</style>
