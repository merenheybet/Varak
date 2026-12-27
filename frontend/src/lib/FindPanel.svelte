<script lang="ts">
  import { onMount } from "svelte";
  import { api, type Match } from "./api";
  import { editor } from "./editor.svelte";
  import Matches from "./Matches.svelte";
  import { cut } from "./text";

  let query = $state("");
  let replacement = $state("");
  let matches = $state.raw<Match[]>([]);
  let chosen = $state<number[]>([]);
  let later = $state(true);
  const unread = $derived(
    editor.doc?.pages.filter((p) => p.status === "queued" || p.status === "running").length ?? 0,
  );
  let field: HTMLInputElement;

  onMount(() => field.focus());

  $effect(() => {
    const [id, wanted] = [editor.id, query];
    // Search again after the text has changed.
    void editor.pages.get(editor.page);
    if (!id || !wanted.trim()) {
      matches = [];
      return;
    }
    let gone = false;
    const timer = setTimeout(async () => {
      const found = await editor.try(() => api.search(id, wanted));
      if (!found || gone) return;
      matches = found;
      chosen = [...found.keys()].filter((i) => found[i]!.exact);
    }, 200);
    return () => {
      gone = true;
      clearTimeout(timer);
    };
  });

  async function replace() {
    const places = chosen.map((i) => {
      const { line, start, end, text, rest } = matches[i]!;
      return {
        line,
        start,
        end,
        found: cut(text, start, end),
        rest: rest && {
          line: rest.line,
          end: rest.end,
          found: cut(rest.text, 0, rest.end),
        },
      };
    });
    if (await editor.replace(replacement, places, later && unread ? query : null)) {
      editor.say(`Changed ${places.length} ${places.length === 1 ? "place" : "places"}`);
      matches = [];
      query = "";
    }
  }
</script>

<aside aria-label="Find and replace">
  <header>
    <h2>Find and replace</h2>
    <button class="plain" onclick={() => (editor.panel = null)} aria-label="Close">✕</button>
  </header>
  <form
    onsubmit={(event) => {
      event.preventDefault();
      void replace();
    }}
  >
    <label>Find <input bind:value={query} bind:this={field} dir="auto" /></label>
    <label>Replace with <input bind:value={replacement} dir="auto" /></label>
    {#if query.trim()}
      <p>{matches.length} found</p>
      {#if matches.length}<Matches {matches} {replacement} bind:chosen />{/if}
      {#if unread && chosen.length}
        <label class="check">
          <input type="checkbox" bind:checked={later} />
          Also on the {unread} pages that are not read yet
        </label>
      {/if}
      <button class="main" disabled={!chosen.length || !matches.length}>
        {replacement ? "Replace" : "Remove"}
        {chosen.length}
      </button>
    {/if}
  </form>
</aside>

<style>
  aside {
    height: 100%;
    overflow-y: auto;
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

  form {
    padding: 12px;
  }

  label {
    display: block;
    margin-bottom: 10px;
  }

  input {
    display: block;
    width: 100%;
    margin-top: 4px;
    padding: 6px 8px;
    border: 1px solid var(--rule);
    border-radius: 4px;
    background: var(--paper);
  }

  .check {
    display: flex;
    gap: 6px;
  }

  .check input {
    width: auto;
    margin: 0;
  }

  p {
    margin: 0;
    color: var(--muted);
  }
</style>
