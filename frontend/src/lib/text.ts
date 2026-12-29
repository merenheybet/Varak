// The backend counts Unicode code points, JavaScript counts UTF-16 units.
import type { Color, Line, Page } from "./api";

export const toUnits = (text: string, points: number): number =>
  [...text].slice(0, points).join("").length;

export const toPoints = (text: string, units: number): number =>
  [...text.slice(0, units)].length;

export const cut = (text: string, start: number, end: number): string =>
  [...text].slice(start, end).join("");

export interface Piece {
  text: string;
  /** Position in the line's words, or -1 for the space between words. */
  word: number;
  /** Where the piece begins in the line, in code points. */
  start: number;
}

/** Splits a line, or the part from start to end, into words and the spaces between. */
export function piecesOf(line: Line, start = 0, end = Infinity): Piece[] {
  const points = [...line.text];
  const result: Piece[] = [];
  let at = start;
  line.words.forEach((word, index) => {
    if (word.start < start || word.end > end) return;
    if (word.start > at)
      result.push({ text: points.slice(at, word.start).join(""), word: -1, start: at });
    result.push({ text: points.slice(word.start, word.end).join(""), word: index, start: word.start });
    at = word.end;
  });
  const last = Math.min(end, points.length);
  if (at < last) result.push({ text: points.slice(at, last).join(""), word: -1, start: at });
  return result;
}

export interface Shade {
  text: string;
  color: Color | null;
  note: string;
}

/** Splits a piece where highlights begin and end. The latest highlight is on top. */
export function shadesOf(piece: Piece, highlights: Line["highlights"]): Shade[] {
  const points = [...piece.text];
  const end = piece.start + points.length;
  const touching = highlights.filter((h) => h.start < end && piece.start < h.end);
  if (!touching.length) return [{ text: piece.text, color: null, note: "" }];
  const borders = new Set([piece.start, end]);
  for (const h of touching) {
    borders.add(Math.max(h.start, piece.start));
    borders.add(Math.min(h.end, end));
  }
  const places = [...borders].sort((a, b) => a - b);
  return places.slice(0, -1).map((from, index) => {
    const to = places[index + 1]!;
    const own = touching.filter((h) => h.start <= from && to <= h.end);
    return {
      text: points.slice(from - piece.start, to - piece.start).join(""),
      color: own.at(-1)?.color ?? null,
      note: own.map((h) => h.note).filter(Boolean).join("\n"),
    };
  });
}

export interface Spot {
  page: number;
  line: number;
  word: number;
}

type Box = { left: number; top: number; right: number; bottom: number };

export function boxOf(polygon: number[][]): Box {
  const xs = polygon.map((p) => p[0]!);
  const ys = polygon.map((p) => p[1]!);
  return {
    left: Math.min(...xs),
    top: Math.min(...ys),
    right: Math.max(...xs),
    bottom: Math.max(...ys),
  };
}

const distance = (value: number, low: number, high: number) =>
  Math.max(low - value, 0, value - high);

/** The word at a place on the scan. x and y are fractions of the page. */
export function spotAt(page: Page, x: number, y: number): Spot | null {
  let best: Spot | null = null;
  let nearest = 0.004; // Lines are thin, so a near miss still counts.
  for (const line of page.lines) {
    const box = boxOf(line.polygon);
    const off = Math.max(
      distance(x, box.left, box.right),
      distance(y, box.top, box.bottom),
    );
    if (off >= nearest) continue;
    let closest = Infinity;
    line.words.forEach((word, index) => {
      const at = boxOf(word.polygon);
      const away =
        distance(x, at.left, at.right) + distance(y, at.top, at.bottom);
      if (away < closest) {
        closest = away;
        best = { page: page.number, line: line.id, word: index };
      }
    });
    nearest = off;
    if (off === 0) break;
  }
  return best;
}
