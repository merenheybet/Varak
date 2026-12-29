<script lang="ts">
  import { onMount } from "svelte";
  import { editor } from "./editor.svelte";

  const alert = $derived(editor.alert!);
  let dialog: HTMLDialogElement;

  onMount(() => dialog.showModal());
</script>

<dialog bind:this={dialog} role="alertdialog" onclose={() => (editor.alert = null)}>
  <h2>{alert.title}</h2>
  <p>{alert.text}</p>
  <div class="choices">
    <!-- Cancel comes first, so that Return never destroys anything. -->
    <button onclick={() => dialog.close()}>Cancel</button>
    <button
      class={{ danger: alert.danger, main: !alert.danger }}
      onclick={() => {
        const { run } = alert;
        dialog.close();
        run();
      }}>{alert.action}</button
    >
  </div>
</dialog>

<style>
  dialog {
    width: 320px;
  }
</style>
