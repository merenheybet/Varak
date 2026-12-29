<script lang="ts">
  import type { Anchor } from "./api";
  import Colors from "./Colors.svelte";
  import { editor } from "./editor.svelte";

  let {
    anchor,
    left,
    top,
    close,
  }: { anchor: Anchor; left: number; top: number; close: () => void } = $props();

  let text = $state("");
  let withNote = $state(false);

  async function send(request: string) {
    if (await editor.ask(request, anchor)) {
      editor.selection = null;
      close();
    }
  }
</script>

<form
  style:left="{left}px"
  style:top="{top}px"
  onsubmit={(event) => {
    event.preventDefault();
    void send(text);
  }}
>
  <q>{anchor.found}</q>
  <div class="mark">
    <Colors
      pick={async (color) => {
        if (await editor.highlight(anchor, color, withNote)) close();
      }}
    />
    <label><input type="checkbox" bind:checked={withNote} /> with a note</label>
  </div>
  <input
    placeholder="Ask for a change, e.g. this should be…"
    aria-label="Comment for the AI"
    bind:value={text}
    onkeydown={(event) => event.key === "Escape" && close()}
  />
  <div>
    <button type="button" onclick={() => send("Fix this")}>Check against scan</button>
    <button class="main" disabled={!text.trim()}>Ask AI</button>
  </div>
</form>

<style>
  form {
    position: absolute;
    z-index: 5;
    width: 330px;
    padding: 10px;
    border: 1px solid var(--rule);
    border-radius: 8px;
    background: var(--paper);
    box-shadow: 0 4px 16px rgb(27 34 44 / 25%);
  }

  q {
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--muted);
  }

  .mark {
    align-items: center;
    margin-top: 8px;
  }

  label {
    white-space: nowrap;
  }

  input:not([type]) {
    width: 100%;
    margin: 8px 0;
    padding: 6px 8px;
    border: 1px solid var(--rule);
    border-radius: 4px;
  }

  div {
    display: flex;
    justify-content: space-between;
  }
</style>
