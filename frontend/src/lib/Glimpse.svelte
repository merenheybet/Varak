<script lang="ts">
  // The checked word, enlarged from the scan, so that both can be compared at a glance.
  import { api, type Doubt } from "./api";
  import { editor } from "./editor.svelte";
  import { boxOf } from "./text";

  let { doubt }: { doubt: Doubt } = $props();

  const WIDTH = 300;
  const HEIGHT = 56;
  let canvas: HTMLCanvasElement;
  let picture = $state.raw<ImageBitmap | null>(null);
  const info = $derived(editor.doc?.pages.find((p) => p.number === doubt.page));
  const page = $derived(doubt.page);
  const angle = $derived(info?.angle ?? 0);

  // One picture serves all words of a page.
  $effect(() => {
    const [id, number, turned] = [editor.id, page, angle];
    if (!id) return;
    let gone = false;
    let own: ImageBitmap | null = null;
    void api
      .image(id, number, 2400, turned)
      .then((blob) => createImageBitmap(blob))
      .then((made) => {
        if (gone) return made.close();
        picture = own = made;
      })
      .catch(() => {});
    return () => {
      gone = true;
      picture = null;
      own?.close();
    };
  });

  $effect(() => {
    const line = editor.pages.get(doubt.page)?.lines.find((l) => l.id === doubt.line);
    const word = line?.words[doubt.word];
    const [across, down] = [WIDTH * devicePixelRatio, HEIGHT * devicePixelRatio];
    canvas.width = across;
    canvas.height = down;
    const pen = canvas.getContext("2d")!;
    if (!picture || !line || !word) return;
    const at = boxOf(word.polygon);
    const [x, y] = [at.left * picture.width, at.top * picture.height];
    const [w, h] = [(at.right - at.left) * picture.width, (at.bottom - at.top) * picture.height];
    // As large as the height allows, but a long word has to fit with something around it.
    const scale = Math.min(down / (h * 1.5), across / (w * 1.25));
    const [seenX, seenY] = [across / scale, down / scale];
    const [left, top] = [x + w / 2 - seenX / 2, y + h / 2 - seenY / 2];
    pen.fillStyle = "#fff";
    pen.fillRect(0, 0, across, down);
    pen.imageSmoothingQuality = "high";
    pen.drawImage(picture, left, top, seenX, seenY, 0, 0, across, down);
    // The neighbours step back. Their place is an estimate, so they stay readable.
    pen.fillStyle = "rgb(255 255 255 / 55%)";
    const [from, to] = [(x - left) * scale - 6, (x + w - left) * scale + 6];
    pen.fillRect(0, 0, Math.max(0, from), down);
    pen.fillRect(to, 0, across, down);
  });
</script>

<button class="plain" title="Show this word on the page" aria-label="Show this word on the page" onclick={() => editor.showChecked()}>
  <canvas bind:this={canvas} style:width="{WIDTH}px" style:height="{HEIGHT}px" aria-hidden="true"></canvas>
</button>

<style>
  button,
  button:hover:not(:disabled) {
    flex: none;
    height: auto;
    padding: 0;
    background: #fff;
    border-radius: 10px;
    overflow: hidden;
    box-shadow: 0 0 0 1px var(--separator);
  }

  canvas {
    display: block;
  }

  @media (prefers-color-scheme: dark) {
    canvas {
      filter: brightness(0.9);
    }
  }
</style>
