<script lang="ts">
  import { onMount, tick } from "svelte";
  import { api } from "./api";
  import { editor } from "./editor.svelte";
  import Suggestion from "./Suggestion.svelte";

  let text = $state("");
  let list: HTMLElement;

  onMount(() => void api.prepare().catch(() => {}));

  $effect(() => {
    void editor.messages;
    void tick().then(() => (list.scrollTop = list.scrollHeight));
  });

  async function send() {
    const request = text;
    text = "";
    if (!(await editor.ask(request))) text = request;
  }
</script>

<aside aria-label="Chat">
  <header>
    <h2>Chat</h2>
    <button
      class="plain"
      disabled={!editor.messages.length}
      onclick={() => editor.id && editor.try(() => api.clearMessages(editor.id!))}
    >
      Clear
    </button>
    <button class="plain" onclick={() => (editor.panel = null)} aria-label="Close chat">✕</button>
  </header>
  <div class="list" bind:this={list} aria-live="polite">
    {#each editor.messages as message (message.id)}
      <div class={["message", message.role, message.state === "failed" && "failed"]}>
        {#if message.quote && message.role === "user"}<q>{message.quote}</q>{/if}
        {#if message.state === "thinking"}
          <p class="muted">Thinking…</p>
        {:else}
          <p dir="auto">{message.text}</p>
          {#if message.state === "rejected"}<p class="muted">Rejected</p>{/if}
        {/if}
        {#if message.proposal && ["open", "found", "applied"].includes(message.state)}
          {#key message.state}<Suggestion {message} />{/key}
        {/if}
      </div>
    {:else}
      <div class="empty">
        <p>Ask for a change in the whole document, for example:</p>
        <p><em>Replace “teh” with “the” everywhere</em></p>
        <p><em>Where is Berlin mentioned?</em></p>
        <p>To ask about one place, select its text.</p>
      </div>
    {/each}
  </div>
  <form
    onsubmit={(event) => {
      event.preventDefault();
      void send();
    }}
  >
    <textarea
      rows="2"
      placeholder="Ask for a change…"
      aria-label="Message"
      bind:value={text}
      onkeydown={(event) => {
        if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
          event.preventDefault();
          void send();
        }
      }}
    ></textarea>
    <div>
      <label title="Clear matches change at once. Uncertain ones still wait for you.">
        <input
          type="checkbox"
          checked={editor.autoApply}
          onchange={(event) => editor.setAutoApply(event.currentTarget.checked)}
        />
        Auto-apply
      </label>
      <button class="main" disabled={!text.trim() || !editor.id}>Send</button>
    </div>
  </form>
</aside>

<style>
  aside {
    display: flex;
    flex-direction: column;
    height: 100%;
    background: var(--soft);
  }

  header {
    display: flex;
    align-items: center;
    height: 36px;
    padding: 0 4px 0 12px;
    background: var(--paper);
    border-bottom: 1px solid var(--rule);
  }

  h2 {
    flex: 1;
    margin: 0;
    font-size: 14px;
  }

  .list {
    flex: 1;
    overflow-y: auto;
    padding: 12px;
  }

  .message {
    margin-bottom: 12px;
  }

  .message p {
    margin: 0;
    overflow-wrap: anywhere;
    white-space: pre-wrap;
  }

  .user {
    width: fit-content;
    max-width: 90%;
    margin-left: auto;
    padding: 6px 12px;
    border-radius: 12px 12px 2px;
    background: var(--green);
    color: #fff;
  }

  q {
    display: block;
    font-size: 12px;
    opacity: 0.85;
    overflow-wrap: anywhere;
  }

  .failed p {
    color: var(--danger);
  }

  .muted,
  .empty {
    color: var(--muted);
  }

  form {
    padding: 10px 12px;
    background: var(--paper);
    border-top: 1px solid var(--rule);
  }

  textarea {
    width: 100%;
    padding: 6px 8px;
    border: 1px solid var(--rule);
    border-radius: 6px;
    resize: none;
  }

  form div {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-top: 6px;
  }

  label {
    display: flex;
    align-items: center;
    gap: 6px;
  }
</style>
