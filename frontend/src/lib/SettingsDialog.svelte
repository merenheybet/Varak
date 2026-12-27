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

  onMount(() => dialog.showModal());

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
  <h2>Models outside this computer</h2>
  <p>
    Everything runs on this computer unless you choose otherwise when you open a file, read a
    page again or ask in the chat. Only then are page images or text sent out.
  </p>

  {@render form("server")}
  {@render form("cloud")}

  <button class="end" onclick={() => dialog.close()}>Close</button>
</dialog>

{#snippet form(name: Name)}
  <form
    onsubmit={(event) => {
      event.preventDefault();
      void save(name, fields[name].key || null);
    }}
  >
    {#if name === "server"}
      <h3>Your own computer</h3>
      <p class="hint">
        Another computer in your network that runs llama.cpp. Start it there with:
        <code>llama-server -hf ggml-org/Qwen3.5-4B-GGUF --host 0.0.0.0 --port 8080 --api-key …</code>
      </p>
    {:else}
      <h3>Cloud server</h3>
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
      <button class="main" disabled={busy}>Save and test</button>
      {#if editor.settings?.[name].has_key}
        <button type="button" disabled={busy} onclick={() => save(name, "")}>Forget key</button>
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
    max-height: 90vh;
    border: 0;
    border-radius: 10px;
    padding: 20px;
    box-shadow: 0 10px 40px rgb(27 34 44 / 40%);
  }

  dialog::backdrop {
    background: rgb(27 34 44 / 50%);
  }

  h2,
  h3 {
    margin: 0 0 6px;
  }

  p {
    margin: 0 0 10px;
  }

  form {
    border-top: 1px solid var(--rule);
    padding: 14px 0;
  }

  .hint {
    color: var(--muted);
  }

  code {
    display: block;
    margin-top: 6px;
    padding: 6px 8px;
    border-radius: 4px;
    background: var(--soft);
    font-size: 12px;
    overflow-wrap: anywhere;
    user-select: all;
  }

  label {
    display: grid;
    grid-template-columns: 100px 1fr;
    align-items: center;
    margin-bottom: 8px;
  }

  input {
    padding: 5px 8px;
    border: 1px solid var(--rule);
    border-radius: 4px;
    min-width: 0;
  }

  .row {
    display: flex;
    align-items: center;
    gap: 8px;
  }

  span {
    color: var(--green);
    overflow-wrap: anywhere;
  }

  .bad {
    color: var(--danger);
  }

  .end {
    display: block;
    margin-left: auto;
  }
</style>
