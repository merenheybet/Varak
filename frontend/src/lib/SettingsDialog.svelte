<script lang="ts">
  import { onMount } from "svelte";
  import { api } from "./api";
  import { editor } from "./editor.svelte";

  let { close }: { close: () => void } = $props();

  type Name = "server" | "cloud";
  const now = (name: Name) => ({
    url: editor.settings?.[name].url ?? "",
    model: editor.settings?.[name].model ?? "",
    key: "",
  });

  let dialog: HTMLDialogElement;
  let fields = $state({ server: now("server"), cloud: now("cloud") });
  let busy = $state(false);
  let results = $state<Partial<Record<Name, { ok: boolean; message: string }>>>({});

  let backups = $state.raw<Awaited<ReturnType<typeof api.backups>>>([]);
  let chosen = $state("");

  onMount(() => {
    dialog.showModal();
    void editor.try(async () => {
      backups = await api.backups();
      chosen = backups[0]?.name ?? "";
    });
  });

  const when = (backup: (typeof backups)[number]) =>
    `${new Date(backup.created * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}, ` +
    `${backup.documents} ${backup.documents === 1 ? "document" : "documents"}` +
    (backup.name.includes("before-restore") ? ", before going back" : "");

  function restore() {
    const backup = backups.find((b) => b.name === chosen);
    if (!backup) return;
    dialog.close();
    editor.alert = {
      title: "Go back to this backup?",
      text: `All texts, corrections, highlights and chats become as they were on ${when(backup)}. The present state is kept as a backup too.`,
      action: "Go Back",
      run: () =>
        void editor.try(async () => {
          await api.restore(backup.name);
          await editor.refresh();
          editor.say("The backup is in place");
        }),
    };
  }

  /** key null keeps the saved key, an empty one removes it. */
  async function save(name: Name, key: string | null) {
    busy = true;
    results[name] = undefined;
    const { url, model } = fields[name];
    const saved = await editor.try(() => api.setHelper(name, { url, model, key }));
    if (saved) {
      editor.settings = saved;
      fields[name] = now(name);
      if (saved[name].ready) {
        const result = await editor.try(() => api.test(name));
        if (result) {
          const models = (result.models ?? []).map((m) => m.split("/").pop());
          // Some clouds offer hundreds of models, so only say whether this one exists.
          const known = !model || (result.models ?? []).includes(model);
          const which =
            models.length <= 3 ? models.join(", ") : known ? model : `no model called “${model}”`;
          const ok = result.ok && (models.length <= 3 || known);
          results[name] = { ok, message: which && result.ok ? `${result.message}: ${which}` : result.message };
        }
      }
    }
    busy = false;
  }
</script>

<dialog bind:this={dialog} onclose={close}>
  <h2>OCRLLM Settings</h2>
  <p>
    Everything runs on this computer unless you choose otherwise when you open a file, read a
    page again or ask in the chat. Only then are page images or text sent out.
  </p>

  <section>
    <h3>Backups</h3>
    <p class="hint">
      Every day, the app copies all texts, corrections and notes, and keeps the last seven
      copies. The scans are not in them, so please keep your original files.
    </p>
    {#if backups.length}
      <div class="row">
        <select aria-label="Backup" bind:value={chosen}>
          {#each backups as backup (backup.name)}<option value={backup.name}>{when(backup)}</option>{/each}
        </select>
        <button type="button" onclick={restore}>Go Back…</button>
      </div>
    {:else}<p>The first one is made soon after the start.</p>{/if}
  </section>

  {@render form("server")}
  {@render form("cloud")}

  <div class="choices"><button class="main" onclick={() => dialog.close()}>Done</button></div>
</dialog>

{#snippet form(name: Name)}
  <form
    onsubmit={(event) => {
      event.preventDefault();
      void save(name, fields[name].key || null);
    }}
  >
    {#if name === "server"}
      <h3>Your Own Computer</h3>
      <p class="hint">
        Another computer in your network that does the reading. The folder “remote” of this
        project has a small server for it, with instructions. A llama-server works as well.
      </p>
    {:else}
      <h3>Cloud Server</h3>
      <p class="hint">
        A rented server or an online service that runs the model for you. It needs an
        OpenAI-style API, and for reading pages a model that understands images. The provider
        may charge for each page.
      </p>
    {/if}
    <label>
      Address
      <input
        bind:value={fields[name].url}
        placeholder={name === "server" ? "192.168.0.12:8080" : "https://api.example.com/v1"}
        required
      />
    </label>
    <label>
      Key
      <input
        type="password"
        autocomplete="off"
        bind:value={fields[name].key}
        placeholder={editor.settings?.[name].has_key ? "saved in your keychain" : "API key, if it needs one"}
      />
    </label>
    <label>
      Model
      <input
        bind:value={fields[name].model}
        placeholder={name === "server" ? "only if it has several" : "as the provider calls it"}
        required={name === "cloud"}
      />
    </label>
    {#if name === "server" && fields.server.url && !fields.server.url.startsWith("https")}
      <p class="hint">
        Pages travel to this address without encryption. That is fine at home, but not in a
        public network.
      </p>
    {/if}
    <div class="row">
      <button disabled={busy}>Save and Test</button>
      {#if editor.settings?.[name].has_key}
        <button type="button" disabled={busy} onclick={() => save(name, "")}>Forget Key</button>
      {/if}
      {#if results[name]}
        <span class={{ bad: !results[name].ok }} role="status">{results[name].message}</span>
      {/if}
    </div>
  </form>
{/snippet}

<style>
  dialog {
    width: 540px;
  }

  h3 {
    margin: 0;
    font-size: 13px;
  }

  form,
  section {
    display: grid;
    gap: 10px;
    margin-top: 14px;
    padding: 14px;
    border-radius: var(--card);
    background: var(--fill);
  }

  .hint {
    color: var(--secondary);
  }

  code {
    display: block;
    margin-top: 6px;
    font-size: 11px;
    overflow-wrap: anywhere;
    user-select: all;
    -webkit-user-select: all;
  }

  label {
    display: grid;
    grid-template-columns: 80px 1fr;
    align-items: center;
  }

  .row {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  span {
    color: var(--success);
    overflow-wrap: anywhere;
  }

  .bad {
    color: var(--danger);
  }
</style>
