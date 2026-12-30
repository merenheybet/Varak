<script lang="ts">
  // Everything that changes how the document is shown, and the check of marked words.
  import { commands, tip } from "./commands.svelte";
  import { editor } from "./editor.svelte";
  import Glimpse from "./Glimpse.svelte";
  import Icon from "./Icon.svelte";

  const total = $derived(editor.doc?.pages.length ?? 0);
  const others = $derived(editor.same - (editor.fix?.saved ? 1 : 0));

  function jump(event: Event & { currentTarget: HTMLInputElement }) {
    const field = event.currentTarget;
    const page = Number(field.value);
    if (page >= 1 && page <= total) editor.goTo(page);
    field.value = String(editor.page);
    field.blur();
  }
</script>

<div class="dock">
  {#if editor.checking}
    {@const { checking, fix } = editor}
    <form
      class="check"
      onsubmit={(event) => {
        event.preventDefault();
        void editor.settle();
      }}
    >
      <Glimpse doubt={checking} />
      <label>
        <small>
          {#if fix}Change <bdi>{checking.text}</bdi> to{:else}Is this right? <em>Words without a mark can be wrong too.</em>{/if}
        </small>
        <input
          aria-label="Correction"
          title="Type the correction here, or click the word in the text"
          dir="auto"
          spellcheck="false"
          readonly={fix?.saved}
          value={fix?.text ?? checking.text}
          oninput={(event) => editor.typeFix(event.currentTarget.value)}
        />
      </label>
      <!-- One button for all three, so that it does not vanish while it is being clicked. -->
      <button class="main" title={tip("settle")}>{fix ? (fix.saved ? "Next" : "Apply Fix") : "Yes, Next"}</button>
      {#if fix?.alone && fix.text.trim() && others > 0 && (fix.saved || others > 1)}
        <!-- Without the default action, the line that is being changed stays open. -->
        <button
          type="button"
          title="Corrects this word wherever it occurs"
          onmousedown={(event) => event.preventDefault()}
          onclick={() => editor.fixAll()}>Fix All {others}</button
        >
      {/if}
      {#if !fix?.saved}<button type="button" onclick={() => editor.check()}>Skip</button>{/if}
      <button
        type="button"
        class="plain"
        aria-label="Stop checking"
        title="Stop Checking"
        onclick={() => {
          editor.checking = null;
          editor.fix = null;
        }}><Icon name="close" size={14} /></button
      >
    </form>
  {/if}

  <div class="row">
    <div class="group" role="group" aria-label="Page">
      <button class="plain" aria-label="Previous page" title="Previous Page" disabled={editor.page <= 1} onclick={() => editor.goTo(editor.page - 1)}>
        <Icon name="up" size={16} />
      </button>
      <input class="page" inputmode="numeric" aria-label="Page" title="Type a number to go to that page" value={editor.page} onchange={jump} onfocus={(event) => event.currentTarget.select()} />
      <span class="of">of {total}</span>
      <button class="plain" aria-label="Next page" title="Next Page" disabled={editor.page >= total} onclick={() => editor.goTo(editor.page + 1)}>
        <Icon name="down" size={16} />
      </button>
    </div>

    <div class="segments" role="group" aria-label="Show">
      {#each [["scan", "scan", "Scan Only"], ["both", "both", "Scan and Text"], ["text", "text", "Text Only"]] as const as [panes, icon, title] (panes)}
        <button aria-pressed={editor.panes === panes} aria-label={title} title={tip(panes)} onclick={() => editor.setPanes(panes)}>
          <Icon name={icon} size={16} />
        </button>
      {/each}
    </div>

    {#if editor.panes !== "text"}
      <div class="group" role="group" aria-label="Size of the scan">
        <button class="plain" aria-label="Zoom out" title={tip("zoomOut")} onclick={commands.zoomOut.run}><Icon name="minus" size={14} /></button>
        <button class="plain value" title={tip("zoomFit")} onclick={commands.zoomFit.run}>{Math.round(editor.zoom * 100)}%</button>
        <button class="plain" aria-label="Zoom in" title={tip("zoomIn")} onclick={commands.zoomIn.run}><Icon name="plus" size={14} /></button>
      </div>
    {/if}

    {#if editor.panes !== "scan"}
      <div class="segments" role="group" aria-label="Show text as">
        <button aria-pressed={editor.view === "lines"} title={tip("lines")} onclick={commands.lines.run}>Lines</button>
        <button aria-pressed={editor.view === "full"} title={tip("full")} onclick={commands.full.run}>Full Text</button>
      </div>
      <div class="group letters" role="group" aria-label="Text size">
        <button class="plain small" aria-label="Smaller text" title={tip("smaller")} onclick={commands.smaller.run}>A</button>
        <button class="plain value" title={tip("normal")} onclick={commands.normal.run}>{Math.round(editor.scale * 100)}%</button>
        <button class="plain large" aria-label="Larger text" title={tip("larger")} onclick={commands.larger.run}>A</button>
      </div>
      <div class="group" role="group" aria-label="Marked words">
        {#if editor.marks}
          <button class="plain" aria-label="Previous marked word" title={tip("previous")} disabled={!editor.doubts.length} onclick={commands.previous.run}><Icon name="back" size={14} /></button>
          <button class="plain count" title={tip("next")} disabled={!editor.doubts.length} onclick={commands.next.run}>
            {editor.doubts.length ? `Check ${editor.doubts.length}` : "Nothing to check"}
          </button>
          <button class="plain" aria-label="Next marked word" title={tip("next")} disabled={!editor.doubts.length} onclick={commands.next.run}><Icon name="next" size={14} /></button>
        {/if}
        <select
          aria-label="Marked words"
          title="Marks Words That May Have Been Misread"
          value={editor.marks}
          onchange={(event) => editor.setMarks(Number(event.currentTarget.value))}
        >
          <option value={0}>No Marks</option>
          <option value={1}>Few Marks</option>
          <option value={2}>More Marks</option>
          <option value={3}>Many Marks</option>
        </select>
      </div>
    {/if}
  </div>
</div>

<style>
  .dock {
    flex: none;
    align-self: center;
    display: flex;
    flex-direction: column;
    gap: 8px;
    max-width: calc(100% - 24px);
    margin: 0 0 12px;
    padding: 6px;
    border-radius: 18px;
    background: var(--raised);
    box-shadow:
      0 0 0 1px var(--separator),
      0 6px 22px rgb(20 24 40 / 12%);
  }

  .row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: center;
    gap: 4px 14px;
  }

  .group {
    display: flex;
    align-items: center;
  }

  .group .plain {
    min-width: 28px;
  }

  .value,
  .count,
  .of {
    font-variant-numeric: tabular-nums;
  }

  .group .value {
    min-width: 50px;
    color: var(--secondary);
  }

  .count {
    color: var(--doubt-line);
    font-weight: 600;
  }

  .count:disabled {
    color: var(--tertiary);
    font-weight: 500;
  }

  .of {
    padding: 0 4px 0 6px;
    color: var(--secondary);
  }

  input.page {
    width: 46px;
    min-height: 26px;
    padding: 0 4px;
    text-align: center;
    font-variant-numeric: tabular-nums;
  }

  .small {
    font-size: 12px;
  }

  .large {
    font-size: 17px;
  }

  select {
    min-height: 28px;
    margin-left: 4px;
    border-color: transparent;
    background-color: var(--fill);
    color: var(--secondary);
  }

  /* In a narrow window, what the buttons beside them do as well gives way first. */
  @container stage (max-width: 1010px) {
    .row {
      gap: 4px 8px;
    }

    .group .value {
      display: none;
    }
  }

  @container stage (max-width: 860px) {
    .letters {
      display: none;
    }
  }

  @container stage (max-width: 740px) {
    .row select {
      display: none;
    }
  }

  .check {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
    padding: 6px 6px 8px;
    border-bottom: 1px solid var(--separator);
    animation: rise 160ms ease-out;
  }

  @keyframes rise {
    from {
      opacity: 0;
      transform: translateY(8px);
    }
  }

  label {
    flex: 1 1 200px;
    display: grid;
    gap: 3px;
    min-width: 180px;
  }

  small bdi {
    padding: 0 4px;
    border-radius: 4px;
    background: var(--checked);
    color: var(--label);
  }

  em {
    font-style: normal;
    color: var(--tertiary);
  }

  label input {
    width: 100%;
    font-size: 17px;
  }
</style>
