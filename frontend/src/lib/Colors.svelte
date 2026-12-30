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
  @media (prefers-color-scheme: dark) {
    button {
      filter: brightness(1.45) saturate(1.1);
    }
  }

  div {
    display: flex;
    gap: 6px;
  }

  button,
  button:hover:not(:disabled) {
    width: 20px;
    height: 20px;
    min-height: 20px;
    padding: 0;
    border-radius: 10px;
    box-shadow: inset 0 0 0 1px var(--separator);
    background: var(--shade);
  }

  button[aria-pressed="true"],
  button[aria-pressed="true"]:hover:not(:disabled) {
    box-shadow: 0 0 0 2px var(--raised), 0 0 0 4px var(--accent);
  }
</style>
