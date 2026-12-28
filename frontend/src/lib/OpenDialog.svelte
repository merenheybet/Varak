<script lang="ts">
  import { onMount } from "svelte";
  import type { Helper, Language } from "./api";
  import { editor } from "./editor.svelte";

  let { file = null, close }: { file?: File | null; close: () => void } = $props();

  const languages: [Language, string][] = [
    ["auto", "Automatic, or several languages"],
    ["en", "English"],
    ["de", "German"],
    ["tr", "Turkish"],
    ["ar", "Arabic"],
    ["el", "Greek"],
    ["ja", "Japanese"],
  ];
  let dialog: HTMLDialogElement;
  let files = $state<FileList>();
  let language = $state<Language>("auto");
  let accurate = $state(false);
  let prepare = $state(false);
  let reader = $state<Helper>("local");
  let busy = $state(false);
  /** Shown once a file turns out to need a password. */
  let locked = $state(false);
  let password = $state("");
  const chosen = $derived(files?.[0] ?? file);

  onMount(() => dialog.showModal());

  async function open() {
    if (!chosen) return;
    busy = true;
    const result = await editor.add(chosen, {
      language,
      accurate,
      prepare,
      reader,
      password,
    });
    if (result === "opened") close();
    if (result === "locked") locked = true;
    busy = false;
  }
</script>

<dialog bind:this={dialog} onclose={close}>
  <form
    onsubmit={(event) => {
      event.preventDefault();
      void open();
    }}
  >
    <h2>Open a document</h2>
    {#if file && !files?.length}<p>{file.name}</p>{/if}
    <input
      type="file"
      aria-label="PDF or image"
      accept=".pdf,.png,.jpg,.jpeg,.tif,.tiff,.webp"
      bind:files
      onchange={() => {
        locked = false;
        password = "";
      }}
    />
    {#if locked}
      <label>
        Password of this PDF
        <input type="password" autocomplete="off" bind:value={password} />
      </label>
      <p>The password is not kept, but the app stores a copy of the file without it.</p>
    {/if}
    <label>
      Language
      <select bind:value={language}>
        {#each languages as [code, name] (code)}<option value={code}>{name}</option>{/each}
      </select>
    </label>
    <fieldset disabled={reader !== "local"}>
      <legend>Quality</legend>
      <label>
        <input type="radio" bind:group={accurate} value={false} />
        Fast: a few seconds per page. For clear modern print
      </label>
      <label>
        <input type="radio" bind:group={accurate} value={true} />
        Accurate: up to a minute or more per page. For handwriting and old or difficult print
      </label>
      {#if language === "ar"}<p>Arabic is read the same way in both.</p>{/if}
    </fieldset>
    <fieldset>
      <legend>Reading</legend>
      <label>
        <input type="radio" bind:group={prepare} value={false} />
        Open right away, and read the pages meanwhile
      </label>
      <label>
        <input type="radio" bind:group={prepare} value={true} />
        Read the whole document first, and show the progress
      </label>
    </fieldset>
    {#if editor.has("server") || editor.has("cloud")}
      <label>
        Read with
        <select bind:value={reader}>
          {#each ["local", "server", "cloud"] as const as helper (helper)}
            {#if editor.has(helper)}<option value={helper}>{editor.nameOf(helper)}</option>{/if}
          {/each}
        </select>
      </label>
      {#if reader !== "local"}
        <p class="warn">Pictures of all pages will be sent to {editor.nameOf(reader)}.</p>
      {/if}
    {/if}
    <div>
      <button type="button" onclick={() => dialog.close()}>Cancel</button>
      <button class="main" disabled={!chosen || busy}>{busy ? "Opening…" : "Open"}</button>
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

  select {
    margin-left: 8px;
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
