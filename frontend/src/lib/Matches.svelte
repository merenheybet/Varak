<script lang="ts">
  import type { Match } from "./api";
  import { editor } from "./editor.svelte";
  import { cut } from "./text";

  let {
    matches,
    replacement,
    chosen = $bindable(null),
  }: {
    matches: Match[];
    /** Null if the matches are only shown. */
    replacement: string | null;
    /** Positions of the ticked matches. Null if nothing can be ticked. */
    chosen?: number[] | null;
  } = $props();

  const LIMIT = 200;
  const order = $derived([
    ...[...matches.keys()].filter((i) => matches[i]!.exact),
    ...[...matches.keys()].filter((i) => !matches[i]!.exact),
  ]);
  const sure = $derived(matches.filter((m) => m.exact).length);

  /** Splits a match so that only the letters that change are marked. */
  function parts(match: Match) {
    // A match can go on in the next line, which is then shown behind it.
    const text = match.rest ? `${match.text} ${match.rest.text}` : match.text;
    const end = match.rest ? match.end + 1 + match.rest.end : match.end;
    const old = [...cut(text, match.start, end)];
    const now = [...(replacement ?? "")];
    let first = 0;
    let last = 0;
    if (replacement !== null) {
      const most = Math.min(old.length, now.length);
      while (first < most && old[first] === now[first]) first++;
      while (last < most - first && old.at(-1 - last) === now.at(-1 - last)) last++;
      // Whole words are easier to read than single letters.
      while (first > 0 && old[first - 1] !== " ") first--;
      while (last > 0 && old.at(-last) !== " ") last--;
    }
    const before = cut(text, 0, match.start) + old.slice(0, first).join("");
    const after =
      old.slice(old.length - last).join("") + cut(text, end, Infinity);
    return {
      before: before.length > 28 ? `…${[...before].slice(-26).join("")}` : before,
      old: old.slice(first, old.length - last).join(""),
      now: now.slice(first, now.length - last).join(""),
      after: after.length > 40 ? `${[...after].slice(0, 38).join("")}…` : after,
    };
  }

  function show(match: Match) {
    const line = editor.pages.get(match.page)?.lines.find((l) => l.id === match.line);
    const word = line?.words.findIndex((w) => w.end > match.start) ?? 0;
    editor.show({ page: match.page, line: match.line, word: Math.max(0, word) }, "both");
  }

  function toggle(index: number) {
    if (!chosen) return;
    chosen = chosen.includes(index)
      ? chosen.filter((i) => i !== index)
      : [...chosen, index];
  }
</script>

<ul>
  {#each order.slice(0, LIMIT) as index, place (index)}
    {@const match = matches[index]!}
    {@const part = parts(match)}
    {#if place === sure && sure < matches.length}
      <li class="note">Uncertain: inside another word, or other capitals</li>
    {/if}
    <li>
      {#if chosen}
        <input
          type="checkbox"
          aria-label="Change this one"
          checked={chosen.includes(index)}
          onchange={() => toggle(index)}
        />
      {/if}
      <button class="plain" onclick={() => show(match)} title="Show this place">
        <small>Page {match.page}{match.edited ? ", corrected by you" : ""}</small>
        <bdi
          >{part.before}{#if replacement === null}<mark>{part.old}</mark
            >{:else}{#if part.old}<del>{part.old}</del>{/if}{#if part.now}<ins
                >{part.now}</ins
              >{/if}{/if}{part.after}</bdi
        >
      </button>
    </li>
  {/each}
  {#if matches.length > LIMIT}
    <li class="note">and {matches.length - LIMIT} more</li>
  {/if}
</ul>

<style>
  ul {
    list-style: none;
    margin: 8px 0;
    padding: 0;
    max-height: 340px;
    overflow-y: auto;
    border: 1px solid var(--separator);
    border-radius: var(--card);
    background: var(--content);
  }

  li {
    display: flex;
    align-items: center;
    padding-left: 8px;
  }

  li + li {
    border-top: 1px solid var(--separator);
  }

  .note {
    padding: 6px 8px;
    font-size: 12px;
    color: var(--secondary);
    background: var(--fill);
  }

  button.plain {
    display: block;
    flex: 1;
    padding: 6px 8px;
    white-space: normal;
    min-width: 0;
    text-align: start;
    border-radius: 0;
  }

  small {
    display: block;
    color: var(--secondary);
  }

  bdi {
    overflow-wrap: anywhere;
  }

  del {
    background: var(--removed);
  }

  ins {
    background: var(--added);
    text-decoration: none;
  }

  mark {
    background: var(--found);
  }
</style>
