<script lang="ts">
  import { onMount } from "svelte";
  import { api, type Doc, type Format } from "./api";
  import { editor } from "./editor.svelte";
  import { save } from "./save";

  let { doc, close }: { doc: Doc; close: () => void } = $props();

  const formats: [Format, string][] = [
    ["docx", "Word (.docx)"],
    ["pdf", "PDF of the scans, with searchable text"],
    ["txt", "Plain text (.txt)"],
    ["md", "Markdown (.md)"],
  ];
  let dialog: HTMLDialogElement;
  let format = $state<Format>("docx");
  // svelte-ignore state_referenced_locally
  const count = doc.pages.length;
  let first = $state(1);
  let last = $state(count);
  let breaks = $state(true);
  let by_line = $state(false);
  let edges = $state(false);
  let marks = $state(true);
  let busy = $state(false);
  const chosen = $derived(doc.pages.filter((p) => p.number >= first && p.number <= last));
  const unread = $derived(chosen.filter((p) => p.status !== "done").length);

  onMount(() => dialog.showModal());

  async function run() {
    busy = true;
    const blob = await editor.try(() =>
      api.export(doc.id, { format, first, last, breaks, by_line, edges, marks }),
    );
    if (blob) {
      const part = first > 1 || last < count ? ` ${first}-${last}` : "";
      const name = `${doc.name.replace(/\.[^.]+$/, "")}${part}.${format}`;
      try {
        editor.say(`Saved ${name} in ${await save(name, blob)}`);
        dialog.close();
      } catch (problem) {
        editor.say(`The file could not be saved: ${problem}`);
      }
    }
    busy = false;
  }
</script>

<dialog bind:this={dialog} onclose={close}>
  <form
    onsubmit={(event) => {
      event.preventDefault();
      void run();
    }}
  >
    <h2>Export</h2>
    <fieldset>
      <legend>Format</legend>
      {#each formats as [value, name] (value)}
        <label><input type="radio" bind:group={format} {value} /> {name}</label>
      {/each}
    </fieldset>
    <label>
      Pages
      <input type="number" aria-label="First page" min="1" max={last} required bind:value={first} />
      to
      <input type="number" aria-label="Last page" min={first} max={count} required bind:value={last} />
    </label>
    {#if format === "pdf"}
      <p>
        The scans stay as they are, but turned pages are put upright. Pages that already show real
        text are not changed, so corrections on them are only in the other formats.
      </p>
    {:else}
      <label><input type="checkbox" bind:checked={breaks} /> Keep the pages apart</label>
      <label><input type="checkbox" bind:checked={by_line} /> Keep every line as on the scan</label>
      <label><input type="checkbox" bind:checked={edges} /> Include headers and footers</label>
    {/if}
    {#if format === "pdf" || format === "docx"}
      <label><input type="checkbox" bind:checked={marks} /> Include highlights and notes</label>
    {/if}
    {#if unread}
      <p class="warn">
        {unread === 1 ? "1 of these pages has" : `${unread} of these pages have`} not been read, so
        {unread === 1 ? "its text is" : "their text is"} missing.
      </p>
    {/if}
    <div>
      <button type="button" onclick={() => dialog.close()}>Cancel</button>
      <button class="main" disabled={busy}>{busy ? "Exporting…" : "Export"}</button>
    </div>
  </form>
</dialog>

<style>
  dialog {
    width: 420px;
    border: 0;
    border-radius: 10px;
    padding: 20px;
    box-shadow: 0 10px 40px rgb(27 34 44 / 40%);
  }

  dialog::backdrop {
    background: rgb(27 34 44 / 50%);
  }

  h2 {
    margin: 0 0 14px;
    font-size: 18px;
  }

  label {
    display: block;
    margin-top: 14px;
  }

  input[type="number"] {
    width: 80px;
    margin: 0 4px;
    padding: 4px 8px;
    border: 1px solid var(--rule);
    border-radius: 4px;
    background: var(--paper);
  }

  fieldset {
    margin: 16px 0 0;
    padding: 0 12px 12px;
    border: 1px solid var(--rule);
    border-radius: 6px;
  }

  .warn {
    margin: 8px 0 0;
    padding: 6px 10px;
    border-radius: 6px;
    background: var(--mark);
  }

  div {
    display: flex;
    justify-content: flex-end;
    gap: 8px;
    margin-top: 20px;
  }
</style>
