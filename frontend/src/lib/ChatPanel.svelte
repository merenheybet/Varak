<script lang="ts">
  import { onMount, tick } from "svelte";
  import { api } from "./api";
  import { editor } from "./editor.svelte";
  import Icon from "./Icon.svelte";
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
    <button class="plain" onclick={() => (editor.panel = null)} aria-label="Close chat"><Icon name="close" size={12} /></button>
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
          onclick={() => (editor.selection = null)}><Icon name="close" size={12} /></button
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
        Apply Clear Changes at Once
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
  }

  header {
    flex: none;
    display: flex;
    align-items: center;
    height: 36px;
    padding: 0 4px 0 14px;
    border-bottom: 1px solid var(--separator);
  }

  h2 {
    flex: 1;
  }

  .list {
    flex: 1;
    overflow-y: auto;
    padding: 14px;
    user-select: text;
    -webkit-user-select: text;
  }

  .message {
    margin-bottom: 14px;
    line-height: 18px;
  }

  .message p {
    overflow-wrap: anywhere;
    white-space: pre-wrap;
  }

  .user {
    width: fit-content;
    max-width: 90%;
    margin-left: auto;
    padding: 7px 12px;
    border-radius: 14px;
    background: var(--fill-strong);
  }

  q {
    display: block;
    font-size: 11px;
    line-height: 14px;
    color: var(--secondary);
    overflow-wrap: anywhere;
  }

  .failed p {
    color: var(--danger);
  }

  .muted,
  .empty {
    color: var(--secondary);
  }

  .empty p {
    margin-bottom: 8px;
  }

  form {
    flex: none;
    padding: 10px 14px 14px;
    border-top: 1px solid var(--separator);
  }

  .about {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 8px;
    padding: 0 2px 0 10px;
    border-radius: var(--radius);
    background: var(--fill);
  }

  .about q {
    display: inline;
    font-size: inherit;
    font-weight: 700;
    color: var(--label);
  }

  .who {
    margin-bottom: 8px;
  }

  select {
    flex: 1;
    min-width: 0;
  }

  textarea {
    display: block;
    width: 100%;
    max-height: 160px;
    resize: none;
    field-sizing: content;
  }

  form div {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-top: 8px;
  }

  label {
    display: flex;
    align-items: center;
    gap: 6px;
  }
</style>
