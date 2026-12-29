<script lang="ts">
  import { onMount } from "svelte";
  import { api, type Match } from "./api";
  import { editor } from "./editor.svelte";
  import Icon from "./Icon.svelte";
  import Matches from "./Matches.svelte";
  import { placesOf } from "./text";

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
    const places = placesOf(chosen.map((i) => matches[i]!));
    if (await editor.replace(replacement, places, later && unread ? query : null)) {
      editor.say(`Changed ${places.length} ${places.length === 1 ? "place" : "places"}`);
      matches = [];
      query = "";
    }
  }
</script>

<aside aria-label="Find and replace">
  <header>
    <h2>Find and Replace</h2>
    <button class="plain" onclick={() => (editor.panel = null)} aria-label="Close" title="Close"><Icon name="close" size={12} /></button>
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

  form {
    padding: 14px;
    overflow-y: auto;
  }

  label {
    display: block;
    margin-bottom: 10px;
  }

  label input:not([type]) {
    display: block;
    width: 100%;
    margin-top: 4px;
  }

  .check {
    display: flex;
    gap: 6px;
  }

  p {
    color: var(--secondary);
  }
</style>
