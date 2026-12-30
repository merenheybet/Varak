<script lang="ts">
  import { api, type Doc } from "./api";
  import { editor } from "./editor.svelte";
  import { near } from "./near";
  import { boxOf, spotAt } from "./text";

  let { info, doc, width }: { info: Doc["pages"][number]; doc: string; width: number } =
    $props();

  let visible = $state(false);
  let picture = $state<string | null>(null);
  let sheet: HTMLElement;

  const page = $derived(editor.pages.get(info.number));
  const spot = $derived(editor.hover?.page === info.number ? editor.hover : null);
  const line = $derived(page?.lines.find((l) => l.id === spot?.line));
  /** The word that is being checked keeps its own mark, wherever the pointer is. */
  const checked = $derived.by(() => {
    const doubt = editor.checking;
    if (doubt?.page !== info.number) return undefined;
    return page?.lines.find((l) => l.id === doubt.line)?.words[doubt.word];
  });
  const word = $derived.by(() => {
    const found = line?.words[spot?.word ?? -1];
    return found === checked ? undefined : found;
  });
  /** The user's highlights. Those of the scan can be seen on it anyway. */
  const own = $derived(
    (page?.lines ?? []).flatMap((l) =>
      l.highlights
        .filter((h) => h.source === "user")
        .flatMap((h) =>
          l.words
            .map((w, index) => ({ w, index }))
            .filter(({ w }) => w.start < h.end && h.start < w.end)
            .map(({ w, index }) => ({ id: `${h.id} ${index}`, color: h.color, polygon: w.polygon })),
        ),
    ),
  );
  // Only a few sizes, so that zooming does not fetch a new picture every time.
  const size = $derived(width * devicePixelRatio > 1200 ? 2400 : 1200);
  // Changes when reading finds out that the page is turned or crooked.
  const angle = $derived(info.angle);

  $effect(() => {
    if (!visible) return;
    void editor.load(info.number);
    let gone = false;
    let url: string | null = null;
    void editor
      .try(() => api.image(doc, info.number, size, angle))
      .then((blob) => {
        if (!blob || gone) return;
        url = URL.createObjectURL(blob);
        picture = url;
      });
    return () => {
      gone = true;
      if (url) URL.revokeObjectURL(url);
      picture = null;
    };
  });

  function find(event: MouseEvent) {
    if (!page) return null;
    const box = sheet.getBoundingClientRect();
    return spotAt(
      page,
      (event.clientX - box.left) / box.width,
      (event.clientY - box.top) / box.height,
    );
  }

  function style(polygon: number[][], pad: number): string {
    const box = boxOf(polygon);
    const percent = (value: number) => `${value * 100}%`;
    return (
      `left:calc(${percent(box.left)} - ${pad}px);top:calc(${percent(box.top)} - ${pad}px);` +
      `width:calc(${percent(box.right - box.left)} + ${2 * pad}px);` +
      `height:calc(${percent(box.bottom - box.top)} + ${2 * pad}px)`
    );
  }
</script>

<!-- The same can be done with the keyboard on the text side. -->
<!-- svelte-ignore a11y_click_events_have_key_events, a11y_no_static_element_interactions -->
<div
  class="sheet"
  data-page={info.number}
  bind:this={sheet}
  style:width="{width}px"
  style:height="{width / info.aspect}px"
  {@attach near((now) => (visible = now))}
  onpointermove={(event) => (editor.hover = find(event))}
  onpointerleave={() => (editor.hover = null)}
  onclick={(event) => {
    const found = find(event);
    if (found) editor.show(found, "text");
  }}
>
  {#if picture}<img src={picture} alt="Page {info.number}" draggable="false" />{/if}
  {#each own as { id, color, polygon } (id)}
    <div class="shade {color}" style={style(polygon, 1)}></div>
  {/each}
  {#if line}<div class="line" style={style(line.polygon, 2)}></div>{/if}
  {#if word}<div class="word" style={style(word.polygon, 1)}></div>{/if}
  {#if checked}<div class="checked" style={style(checked.polygon, 2)}></div>{/if}
</div>

<style>
  .sheet {
    position: relative;
    margin: 0 auto 14px;
    background: #fff;
    box-shadow: 0 0 0 1px var(--separator), 0 4px 16px rgb(20 24 40 / 10%);
    border-radius: 6px;
    cursor: pointer;
  }

  /* White paper would glow in a dark window. */
  @media (prefers-color-scheme: dark) {
    .sheet {
      filter: brightness(0.86);
    }
  }

  img {
    display: block;
    width: 100%;
    height: 100%;
    border-radius: inherit;
  }

  .checked,
  .line,
  .shade,
  .word {
    position: absolute;
    pointer-events: none;
    mix-blend-mode: multiply;
  }

  /* Mostly a frame, because the word has to stay readable on dark photos. */
  .checked {
    background: rgb(255 225 77 / 22%);
    border-radius: 3px;
    box-shadow: 0 0 0 2px #9a5b00;
  }

  .shade {
    border-radius: 3px;
    background: var(--shade);
  }

  .line {
    border-radius: 4px;
    background: color-mix(in srgb, var(--accent) 12%, transparent);
  }

  /* Soft edges, because the position within the line is an estimate. */
  .word {
    background: color-mix(in srgb, var(--accent) 38%, transparent);
    border-radius: 4px;
    box-shadow: 0 0 6px 3px color-mix(in srgb, var(--accent) 38%, transparent);
  }
</style>
