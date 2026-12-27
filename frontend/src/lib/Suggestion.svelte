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

  async function decide(accept: boolean) {
    busy = true;
    await editor.try(() =>
      accept ? api.apply(message.id, chosen ?? []) : api.reject(message.id),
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
  <div>
    <button class="main" disabled={busy || !chosen?.length} onclick={() => decide(true)}>
      Apply {proposal.matches.length > 1 ? chosen?.length : ""}
    </button>
    <button disabled={busy} onclick={() => decide(false)}>Reject</button>
  </div>
{/if}

<style>
  div {
    display: flex;
    gap: 8px;
  }
</style>
