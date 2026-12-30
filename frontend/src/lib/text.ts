// The backend counts Unicode code points, JavaScript counts UTF-16 units.
import type { Color, Line, Match, Page, Place } from "./api";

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

/** The words of a line as text. */
export const wordsOf = (line: Line): string[] =>
  line.words.map((word) => cut(line.text, word.start, word.end));

/** Splits a corrected text in the same way as the line it comes from. */
export function splitLike(line: Line, text: string): string[] {
  // Japanese has no spaces, so there every character is a word.
  const single = line.words.length > 1 && line.words.every((w) => w.end - w.start === 1);
  return single ? [...text].filter((c) => c.trim()) : text.split(/\s+/).filter(Boolean);
}

/**
 * What became of one word after its line was changed: its new position if it is still the
 * same, or else what it was replaced with. alone is false if its neighbours changed too.
 */
export function followWord(
  before: string[],
  after: string[],
  index: number,
): { index: number } | { fix: string; alone: boolean } {
  const most = Math.min(before.length, after.length);
  let first = 0;
  while (first < most && before[first] === after[first]) first++;
  if (index < first) return { index };
  let last = 0;
  while (last < most - first && before.at(-1 - last) === after.at(-1 - last)) last++;
  if (index >= before.length - last) return { index: index + after.length - before.length };
  return {
    fix: after.slice(first, after.length - last).join(" "),
    alone: before.length - last - first === 1,
  };
}

/** The one word that a correction has replaced, or null if more or less has changed. */
export function onlyChange(before: string[], after: string[]): [string, string] | null {
  if (before.length !== after.length) return null;
  const places = before.flatMap((word, index) => (word === after[index] ? [] : [index]));
  if (places.length !== 1) return null;
  const [from, to] = trimBoth(before[places[0]!]!, after[places[0]!]!);
  // Short words are often right elsewhere, and numbers nearly always.
  return [...from].length > 3 && !/\d/.test(from) ? [from, to] : null;
}

/** Leaves out punctuation that both have at their ends, to find the word elsewhere too. */
export function trimBoth(from: string, to: string): [string, string] {
  const [a, b] = [[...from], [...to]];
  const mark = /[\p{P}\p{S}]/u;
  while (a.length > 1 && b.length > 1 && a[0] === b[0] && mark.test(a[0]!)) {
    a.shift();
    b.shift();
  }
  while (a.length > 1 && b.length > 1 && a.at(-1) === b.at(-1) && mark.test(a.at(-1)!)) {
    a.pop();
    b.pop();
  }
  return [a.join(""), b.join("")];
}

export const placesOf = (matches: Match[]): Place[] =>
  matches.map(({ line, start, end, text, rest }) => ({
    line,
    start,
    end,
    found: cut(text, start, end),
    rest: rest && { line: rest.line, end: rest.end, found: cut(rest.text, 0, rest.end) },
  }));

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
