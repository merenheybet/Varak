// Browsers download files themselves. A desktop window can offer its own way.
type Save = (name: string, data: ArrayBuffer) => Promise<string | null>;

/** Saves a file and tells its name, or null if the user has changed their mind. */
export async function save(name: string, blob: Blob): Promise<string | null> {
  const own = (window as { OCRLLM?: { save?: Save } }).OCRLLM?.save;
  if (own) return own(name, await blob.arrayBuffer());
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
  return name;
}
