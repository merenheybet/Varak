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
    <label><input type="checkbox" bind:checked={withNote} /> With a Note</label>
  </div>
  <input
    placeholder="Ask for a change, e.g. this should be…"
    aria-label="Comment for the AI"
    bind:value={text}
    onkeydown={(event) => event.key === "Escape" && close()}
  />
  <div>
    <button type="button" onclick={() => send("Fix this")}>Check Against Scan</button>
    <button class="main" disabled={!text.trim()}>Ask AI</button>
  </div>
</form>

<style>
  form {
    position: absolute;
    z-index: 5;
    width: 336px;
    padding: 12px;
    border-radius: 10px;
    background: var(--raised);
    box-shadow:
      0 0 0 0.5px var(--separator),
      0 8px 28px var(--shadow);
    user-select: none;
    -webkit-user-select: none;
  }

  q {
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    color: var(--secondary);
  }

  div {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-top: 10px;
  }

  label {
    display: flex;
    align-items: center;
    gap: 5px;
  }

  input:not([type]) {
    width: 100%;
    margin-top: 10px;
  }
</style>
