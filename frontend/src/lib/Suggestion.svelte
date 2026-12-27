<script lang="ts">
  import { api, type Message } from "./api";
  import { editor } from "./editor.svelte";
  import Matches from "./Matches.svelte";

  let { message }: { message: Message } = $props();

  const proposal = $derived(message.proposal!);
  const open = $derived(message.state === "open");
  // svelte-ignore state_referenced_locally
  let chosen = $state<number[] | null>(
    open ? [...proposal.matches.keys()].filter((i) => proposal.matches[i]!.exact) : null,
  );
  let busy = $state(false);
  let later = $state(true);

  async function decide(accept: boolean) {
    busy = true;
    await editor.try(() =>
      accept ? api.apply(message.id, chosen ?? [], later && !!proposal.later) : api.reject(message.id),
    );
    busy = false;
  }
</script>

<Matches
  matches={proposal.matches}
  replacement={proposal.replacement}
  bind:chosen={() => (open ? chosen : null), (value) => (chosen = value)}
/>
{#if open}
  {#if proposal.later}
    <label>
      <input type="checkbox" bind:checked={later} />
      Also change it on pages that are read later
    </label>
  {/if}
  <div>
    <button class="main" disabled={busy || !chosen?.length} onclick={() => decide(true)}>
      Apply {proposal.matches.length > 1 ? chosen?.length : ""}
    </button>
    <button disabled={busy} onclick={() => decide(false)}>Reject</button>
  </div>
{/if}

<style>
  label {
    display: block;
    margin-bottom: 8px;
  }

  div {
    display: flex;
    gap: 8px;
  }
</style>
