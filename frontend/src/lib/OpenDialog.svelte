<script lang="ts">
  import { onMount } from "svelte";
  import type { Helper, Language } from "./api";
  import { editor } from "./editor.svelte";

  let { file = null, close }: { file?: File | null; close: () => void } = $props();

  const languages: [Language, string][] = [
    ["auto", "Automatic, or Several Languages"],
    ["en", "English"],
    ["de", "German"],
    ["tr", "Turkish"],
    ["ar", "Arabic"],
    ["el", "Greek"],
    ["ja", "Japanese"],
  ];
  let dialog: HTMLDialogElement;
  let picker: HTMLInputElement;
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

  onMount(() => {
    dialog.showModal();
    // Without a file there is nothing to decide yet, so choosing one comes first.
    if (!file && navigator.userActivation?.isActive) picker.click();
  });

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
    <h2>Open a Document</h2>
    <div class="file">
      <span class={{ none: !chosen }}>{chosen?.name ?? "No file chosen"}</span>
      <button type="button" onclick={() => picker.click()}>Choose…</button>
      <input
        type="file"
        hidden
        aria-label="PDF or image"
        accept=".pdf,.png,.jpg,.jpeg,.tif,.tiff,.webp"
        bind:this={picker}
        bind:files
        onchange={() => {
          locked = false;
          password = "";
        }}
      />
    </div>
    {#if locked}
      <label class="row">
        Password of this PDF
        <input type="password" autocomplete="off" bind:value={password} />
      </label>
      <p>The password is not kept, but the app stores a copy of the file without it.</p>
    {/if}
    <label class="row">
      Language
      <select bind:value={language}>
        {#each languages as [code, name] (code)}<option value={code}>{name}</option>{/each}
      </select>
    </label>
    <fieldset disabled={reader !== "local"}>
      <legend>Quality</legend>
      <label>
        <input type="radio" bind:group={accurate} value={false} />
        Fast, a few seconds per page. For clear modern print.
      </label>
      <label>
        <input type="radio" bind:group={accurate} value={true} />
        Accurate, up to a minute or more per page. For handwriting and old or difficult print.
      </label>
      {#if language === "ar"}<p>Arabic is read the same way in both.</p>{/if}
    </fieldset>
    <fieldset>
      <legend>Reading</legend>
      <label>
        <input type="radio" bind:group={prepare} value={false} />
        Open right away, and read the pages meanwhile.
      </label>
      <label>
        <input type="radio" bind:group={prepare} value={true} />
        Read the whole document first, and show the progress.
      </label>
    </fieldset>
    {#if editor.has("server") || editor.has("cloud")}
      <label class="row">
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
    <div class="choices">
      <button type="button" onclick={() => dialog.close()}>Cancel</button>
      <button class="main" disabled={!chosen || busy}>{busy ? "Opening…" : "Open"}</button>
    </div>
  </form>
</dialog>

<style>
  label {
    display: flex;
    align-items: baseline;
    gap: 6px;
  }

  .row {
    align-items: center;
    justify-content: space-between;
    margin: 0 0 14px;
  }

  .file {
    display: flex;
    align-items: center;
    gap: 10px;
    margin-bottom: 14px;
  }

  .file span {
    flex: 1;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .none {
    color: var(--secondary);
  }

  p {
    margin-bottom: 12px;
    color: var(--secondary);
  }

  .warn {
    color: inherit;
  }
</style>
