<script lang="ts">
  import { onMount } from "svelte";
  import { api } from "./api";
  import { editor } from "./editor.svelte";

  let { close }: { close: () => void } = $props();

  let dialog: HTMLDialogElement;
  let url = $state(editor.settings?.server.url ?? "");
  let model = $state(editor.settings?.server.model ?? "");
  let serverKey = $state("");
  let claudeModel = $state(editor.settings?.claude.model ?? "");
  let claudeKey = $state("");
  let busy = $state(false);
  let results = $state<Record<string, { ok: boolean; message: string } | undefined>>({});

  onMount(() => dialog.showModal());

  async function save(name: "server" | "claude", key: string | null) {
    busy = true;
    results[name] = undefined;
    const saved = await editor.try(() =>
      name === "server"
        ? api.setServer({ url, model, key })
        : api.setClaude({ model: claudeModel, key }),
    );
    if (saved) {
      editor.settings = saved;
      url = saved.server.url;
      serverKey = claudeKey = "";
      if (saved[name].ready) {
        const result = await editor.try(() => api.test(name));
        if (result) {
          const models = result.models?.length ? `: ${result.models.slice(0, 3).join(", ")}` : "";
          results[name] = { ok: result.ok, message: result.message + models };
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

  <form
    onsubmit={(event) => {
      event.preventDefault();
      void save("server", serverKey || null);
    }}
  >
    <h3>Your own server</h3>
    <p class="hint">
      Another computer that runs llama.cpp, or any service with an OpenAI-style API. On the
      other computer:
      <code>llama-server -hf ggml-org/Qwen3.5-4B-GGUF --host 0.0.0.0 --port 8080 --api-key …</code>
    </p>
    <label>Address <input bind:value={url} placeholder="192.168.0.12:8080" required /></label>
    <label>Model name <input bind:value={model} placeholder="only if the server has several" /></label>
    <label>
      Key
      <input
        type="password"
        autocomplete="off"
        bind:value={serverKey}
        placeholder={editor.settings?.server.has_key ? "saved" : "if the server asks for one"}
      />
    </label>
    {#if url && !url.startsWith("https")}
      <p class="hint">
        Pages travel to this address without encryption. That is fine at home, but not in a
        public network.
      </p>
    {/if}
    {@render result("server", !!editor.settings?.server.has_key)}
  </form>

  <form
    onsubmit={(event) => {
      event.preventDefault();
      void save("claude", claudeKey || null);
    }}
  >
    <h3>Claude</h3>
    <p class="hint">
      Needs an API key from Anthropic, which charges for each page and question. The key is kept
      in your system's keychain.
    </p>
    <label>
      API key
      <input
        type="password"
        autocomplete="off"
        bind:value={claudeKey}
        placeholder={editor.settings?.claude.has_key ? "saved" : "sk-ant-…"}
      />
    </label>
    <label>Model <input bind:value={claudeModel} required /></label>
    {@render result("claude", !!editor.settings?.claude.has_key)}
  </form>

  <button class="end" onclick={() => dialog.close()}>Close</button>
</dialog>

{#snippet result(name: "server" | "claude", hasKey: boolean)}
  <div class="row">
    <button class="main" disabled={busy}>Save and test</button>
    {#if hasKey}
      <button type="button" disabled={busy} onclick={() => save(name, "")}>Forget key</button>
    {/if}
    {#if results[name]}
      <span class={{ bad: !results[name].ok }} role="status">{results[name].message}</span>
    {/if}
  </div>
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
