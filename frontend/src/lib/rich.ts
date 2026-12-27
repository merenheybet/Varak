// The little formatting that answers may contain. Returns data, never HTML, so nothing
// in a document or an answer can become part of the page.
export type Piece = { text: string; bold?: boolean; page?: number };
export type Block =
  | { kind: "text"; pieces: Piece[] }
  | { kind: "list"; ordered: boolean; items: { level: number; pieces: Piece[] }[] };

const PAGE = /((?:pages?|Seiten?|S\.|sayfa|صفحة|σελίδα)\s?)(\d{1,5})/gi;

function linked(text: string, bold: boolean): Piece[] {
  const result: Piece[] = [];
  let at = 0;
  for (const match of text.matchAll(PAGE)) {
    if (match.index > at) result.push({ text: text.slice(at, match.index), bold });
    result.push({ text: match[0], bold, page: Number(match[2]) });
    at = match.index + match[0].length;
  }
  if (at < text.length) result.push({ text: text.slice(at), bold });
  return result;
}

export function pieces(text: string): Piece[] {
  // Every second part was between two pairs of stars.
  const parts = text.split("**");
  return parts.flatMap((part, index) => {
    // While an answer is being written, the closing stars may still be missing.
    const bold = index % 2 === 1 && index < parts.length - 1;
    return linked(part.replace(/^#+ /, ""), bold);
  });
}

export function blocks(text: string): Block[] {
  const result: Block[] = [];
  let open = false; // The last block still takes lines.
  for (const line of text.split("\n")) {
    if (!line.trim()) {
      open = false;
      continue;
    }
    const item = /^(\s*)([-*•]|\d+[.)])\s+(.*)$/.exec(line);
    const last = result[result.length - 1];
    if (item) {
      const ordered = /\d/.test(item[2]!);
      const level = Math.min(2, Math.floor(item[1]!.length / 2));
      const entry = { level, pieces: pieces(item[3]!) };
      if (last?.kind === "list" && (level > 0 || last.ordered === ordered))
        last.items.push(entry);
      else result.push({ kind: "list", ordered, items: [entry] });
      open = true;
    } else if (open && last?.kind === "text") {
      last.pieces.push({ text: " " }, ...pieces(line.trim()));
    } else if (open && last?.kind === "list") {
      last.items[last.items.length - 1]!.pieces.push({ text: " " }, ...pieces(line.trim()));
    } else {
      result.push({ kind: "text", pieces: pieces(line.trim()) });
      open = true;
    }
  }
  return result;
}
