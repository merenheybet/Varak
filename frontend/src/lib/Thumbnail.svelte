<script lang="ts">
  import { api, type Doc } from "./api";
  import { near } from "./near";

  let { page, doc }: { page: Doc["pages"][number]; doc: string } = $props();

  let visible = $state(false);
  let picture = $state<string | null>(null);

  // Only loaded in view, and quietly: a missing picture is no problem.
  $effect(() => {
    if (!visible) return;
    let gone = false;
    let url: string | null = null;
    void api
      .image(doc, page.number, 300, page.angle)
      .then((blob) => {
        if (!gone) picture = url = URL.createObjectURL(blob);
      })
      .catch(() => {});
    return () => {
      gone = true;
      if (url) URL.revokeObjectURL(url);
      picture = null;
    };
  });
</script>

<div style:aspect-ratio={page.aspect} {@attach near((now) => (visible = now))}>
  {#if picture}<img src={picture} alt="" draggable="false" />{/if}
</div>

<style>
  div {
    width: 100%;
    max-width: 104px;
    max-height: 160px;
    background: #fff;
    border-radius: 4px;
    box-shadow: 0 0 0 0.5px rgb(0 0 0 / 25%), 0 1px 3px rgb(0 0 0 / 18%);
    overflow: hidden;
  }

  img {
    display: block;
    width: 100%;
    height: 100%;
  }
</style>
