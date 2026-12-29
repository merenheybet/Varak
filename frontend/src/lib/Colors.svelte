<script lang="ts" module>
  import type { Color } from "./api";

  export const colors: Color[] = ["yellow", "orange", "red", "pink", "green", "blue", "purple"];
</script>

<script lang="ts">
  let { chosen = null, pick }: { chosen?: Color | null; pick: (color: Color) => void } = $props();
</script>

<div role="group" aria-label="Highlight colour">
  {#each colors as color (color)}
    <button
      type="button"
      class={color}
      aria-label={color}
      title={color}
      aria-pressed={chosen === color}
      onclick={() => pick(color)}
    ></button>
  {/each}
</div>

<style>
  div {
    display: flex;
    gap: 6px;
  }

  button,
  button:hover:not(:disabled) {
    width: 22px;
    height: 22px;
    padding: 0;
    border: 1px solid rgb(27 34 44 / 25%);
    background: var(--shade);
  }

  button:hover,
  button[aria-pressed="true"] {
    box-shadow: 0 0 0 2px var(--paper), 0 0 0 4px var(--edited);
  }
</style>
