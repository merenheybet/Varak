<script lang="ts">
  import { onMount, tick } from "svelte";
  import { api } from "./api";
  import { editor } from "./editor.svelte";
  import Rich from "./Rich.svelte";
  import Suggestion from "./Suggestion.svelte";

  let text = $state("");
  let list: HTMLElement;

  onMount(() => void api.prepare().catch(() => {}));

  $effect(() => {
    void editor.messages;
    void editor.writing;
    void tick().then(() => (list.scrollTop = list.scrollHeight));
  });

  async function send() {
    const request = text;
    const about = editor.selection;
    text = "";
    editor.selection = null;
    if (!(await editor.ask(request, about))) {
      text = request;
      editor.selection = about;
    }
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
          {#if editor.writing?.message === message.id}
            <Rich text={editor.writing.text} />
          {:else}
            <p class="muted">Thinking…</p>
          {/if}
        {:else}
          {#if message.role === "assistant"}
            <Rich text={message.text} />
          {:else}
            <p dir="auto">{message.text}</p>
          {/if}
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
        <p><em>What is this page about?</em></p>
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
    {#if editor.selection}
      <p class="about">
        <span>About the selected <q dir="auto">{editor.selection.found}</q></span>
        <button
          type="button"
          class="plain"
          aria-label="Ask about the whole document instead"
          title="Ask about the whole document instead"
          onclick={() => (editor.selection = null)}>✕</button
        >
      </p>
    {/if}
    <textarea
      rows="2"
      placeholder={editor.selection ? "What about it? For example: this should be…" : "Ask for a change…"}
      aria-label="Message"
      bind:value={text}
      onkeydown={(event) => {
        if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
          event.preventDefault();
          void send();
        }
      }}
    ></textarea>
    {#if editor.has("server") || editor.has("cloud")}
      <label class="who">
        Answered by
        <select bind:value={editor.helper}>
          {#each ["local", "server", "cloud"] as const as helper (helper)}
            {#if editor.has(helper)}<option value={helper}>{editor.nameOf(helper)}</option>{/if}
          {/each}
        </select>
      </label>
      {#if editor.helper !== "local"}
        <p class="muted">Your question and text from some pages are sent there.</p>
      {/if}
    {/if}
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

  .about {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 2px 2px 2px 8px;
    border-left: 3px solid var(--green);
    background: var(--soft);
  }

  .about q {
    display: inline;
    font-weight: 600;
    opacity: 1;
  }

  .who {
    margin-bottom: 6px;
  }

  select {
    flex: 1;
    min-width: 0;
    padding: 3px 6px;
    border: 1px solid var(--rule);
    border-radius: 4px;
    background: var(--paper);
  }

  form p {
    margin: 0 0 6px;
    font-size: 12px;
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
