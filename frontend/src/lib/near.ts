/** Tells when an element comes close to the visible part of its scroll area. */
export const near = (change: (near: boolean) => void) => (node: HTMLElement) => {
  const root = node.closest<HTMLElement>("[data-scroll]");
  const watcher = new IntersectionObserver(
    (entries) => change(entries[entries.length - 1]!.isIntersecting),
    { root, rootMargin: "900px 0px" },
  );
  watcher.observe(node);
  return () => watcher.disconnect();
};

/** The number of the page that fills the upper part of a scroll area. */
export function pageInView(area: HTMLElement): number {
  const line = area.getBoundingClientRect().top + area.clientHeight * 0.35;
  let found = 1;
  for (const child of area.querySelectorAll<HTMLElement>("[data-page]")) {
    if (child.getBoundingClientRect().top > line) break;
    found = Number(child.dataset.page);
  }
  return found;
}
