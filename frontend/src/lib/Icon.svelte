<script lang="ts" module>
  // Drawn for this app: 18 x 18, lines of 1.5. Symbols of a system may only be used there.
  const shapes = {
    shelf: "M3 3.500h3v11H3zM7.500 3.500h3v11h-3zM12 4.300l2.600-.700 2.400 10.300-2.700.700z",
    both: "M2.500 3.500h5.500v11H2.500zM10 3.500h5.500v11H10z",
    scan: "M4.500 2.500h9v13h-9zM4.500 9h9",
    text: "M3.500 4.500h11M3.500 9h11M3.500 13.500h7",
    fit: "M2.500 9h13M5.500 6 2.500 9l3 3M12.500 6l3 3-3 3",
    sidebar: "M2.5 5a1.5 1.5 0 0 1 1.5-1.5h10A1.5 1.5 0 0 1 15.500 5v8a1.500 1.500 0 0 1-1.500 1.500H4A1.500 1.500 0 0 1 2.500 13zM7 3.500v11M4.300 6h1M4.300 8.200h1",
    back: "M11 3.500 5.500 9l5.500 5.500",
    next: "M7 3.500 12.500 9 7 14.500",
    up: "M3.500 11.500 9 6l5.500 5.500",
    down: "M3.500 6.500 9 12l5.500-5.500",
    plus: "M9 3.500v11M3.500 9h11",
    minus: "M3.500 9h11",
    find: "M8 13A5 5 0 1 0 8 3a5 5 0 0 0 0 10zM11.700 11.700l3.300 3.300",
    highlighter: "M10.800 3.300 14.700 7.200 8.800 13.100l-3.900-3.900zM4.900 9.200 4 12.200l1.800 1.800 3-.900M2.500 15.500h13",
    chat: "M4 3.500h10A1.500 1.500 0 0 1 15.500 5v6a1.500 1.500 0 0 1-1.500 1.500H9L5.500 15.500v-3H4A1.500 1.500 0 0 1 2.500 11V5A1.500 1.500 0 0 1 4 3.500z",
    export: "M9 11V2.700M6 5.500l3-3 3 3M5.500 8H4.500v7h9V8h-1",
    more: "M4.200 9h.010M9 9h.010M13.800 9h.010",
    close: "M5 5l8 8M13 5l-8 8",
    pause: "M6.500 4v10M11.500 4v10",
    play: "M6 3.800v10.400L14 9z",
    pages: "M3.500 3.500h4.500v5H3.500zM10 3.500h4.500v5H10zM3.500 10.500h4.500v4H3.500zM10 10.500h4.500v4H10z",
    picture: "M4.500 2.500h9v13h-9zM6.500 5.500h5M6.500 8h5M6.500 10.500h3",
    warning: "M9 3 16 15H2zM9 7.500v3.500M9 13h.010",
    check: "M4 9.500 7.500 13 14 5.500",
    undo: "M6 4 3 7l3 3M3.500 7H11a4 4 0 0 1 0 8H7",
    redo: "M12 4l3 3-3 3M14.500 7H7a4 4 0 0 0 0 8h4",
    trash: "M3.500 5h11M7 5V3.500h4V5M5 5l.700 10h6.600L13 5M7.700 7.800v4.500M10.300 7.800v4.500",
    again: "M14.500 9a5.500 5.500 0 1 1-1.700-4M14.500 2.500v3h-3",
    settings: "M3 5.500h6M12 5.500h3M3 12.500h3M9 12.500h6M10.500 7.300a1.800 1.800 0 1 0 0-3.600 1.800 1.800 0 0 0 0 3.600zM7.500 14.300a1.800 1.800 0 1 0 0-3.600 1.800 1.800 0 0 0 0 3.600z",
    target: "M9 14a5 5 0 1 0 0-10 5 5 0 0 0 0 10zM9 2v3M9 13v3M2 9h3M13 9h3",
  };
  export type IconName = keyof typeof shapes;
</script>

<script lang="ts">
  let { name, size = 18 }: { name: IconName; size?: number } = $props();
</script>

<svg
  width={size}
  height={size}
  viewBox="0 0 18 18"
  fill="none"
  stroke="currentColor"
  stroke-width={name === "more" ? 2.6 : 1.5}
  stroke-linecap="round"
  stroke-linejoin="round"
  aria-hidden="true"><path d={shapes[name]} /></svg
>

<style>
  svg {
    flex: none;
  }
</style>
