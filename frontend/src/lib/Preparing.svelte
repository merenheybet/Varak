<script lang="ts">
  import type { Doc } from "./api";
  import { editor } from "./editor.svelte";

  let { doc }: { doc: Doc } = $props();

  const done = $derived(doc.pages.filter((p) => p.status === "done"));
  const failed = $derived(doc.pages.filter((p) => p.status === "failed").length);
  const left = $derived(doc.pages.length - done.length - failed);

  /** From the pages read so far. The latest ones say most about the current speed. */
  const wait = $derived.by(() => {
    const times = done.slice(-10).map((p) => p.seconds ?? 0).filter((s) => s > 0);
    if (times.length < 2) return null;
    const seconds = (times.reduce((a, b) => a + b, 0) / times.length) * left;
    if (seconds < 90) return "about a minute left";
    if (seconds < 5400) return `about ${Math.round(seconds / 60)} minutes left`;
    return `about ${(seconds / 3600).toFixed(1)} hours left`;
  });
</script>

<div class="box">
  <h1>{doc.name}</h1>
  <p class="count" role="status">
    {done.length}/{doc.pages.length} pages read
  </p>
  <progress max={doc.pages.length} value={done.length + failed}></progress>
  <p>
    {editor.paused ? "Paused" : (wait ?? "Working out how long this takes…")}
    {#if failed}<br />{failed} could not be read{/if}
  </p>
  <p class="hint">You can work in another tab meanwhile. This one shows when it is ready.</p>
  <div>
    <button onclick={() => editor.setPaused(!editor.paused)}>
      {editor.paused ? "Resume" : "Pause"}
    </button>
    <button class="main" onclick={() => editor.setPrepare(doc.id, false)}>Open it now</button>
  </div>
</div>

<style>
  .box {
    place-self: center;
    width: min(460px, 90%);
    text-align: center;
  }

  h1 {
    font-size: 20px;
    overflow-wrap: anywhere;
  }

  .count {
    font-size: 28px;
    margin: 20px 0 8px;
    font-variant-numeric: tabular-nums;
  }

  progress {
    width: 100%;
    height: 12px;
    accent-color: var(--green);
  }

  .hint {
    color: var(--muted);
  }

  div div {
    display: flex;
    justify-content: center;
    gap: 8px;
    margin-top: 20px;
  }
</style>
