// The text of the script: finding words in it, and where they are on the page (`.under` holds the same text, laid out alike).
import { $ } from './lib.js';

export const area = () => $('#text');

/** Where a quote is, however its spaces, case and apostrophes are written. */
export function find(text, quote, from = 0) {
  const tokens = (quote || '').toLowerCase().replaceAll('’', "'").match(/[a-z0-9']+/g);
  if (!tokens) return null;
  const m = new RegExp(`(?<![a-z0-9'’])${tokens.map(t => t.replaceAll("'", "['’]")).join("[^a-z0-9'’]+")}(?![a-z0-9'’])`, 'i').exec(text.slice(from));
  if (!m) return null;
  // the punctuation around the words belongs to them when it is quoted too: `(a cat).`, `3%.`
  const start = from + m.index, end = start + m[0].length, quoted = quote.trim(), mark = /[^\s\p{L}\p{N}]/u;
  const before = mark.test(quoted[0]) ? /[^\s\p{L}\p{N}]*$/u.exec(text.slice(from, start))[0].length : 0;
  const after = mark.test(quoted.at(-1)) ? /^[^\s\p{L}\p{N}]*/u.exec(text.slice(end))[0].length : 0;
  return [start - before, end + after];
}

const letter = c => /[a-z0-9'’]/i.test(c || '');

/** The same stretch in whole words, without spaces around it. null: there are no words in it. */
export function whole(text, [a, b]) {
  while (a < b && /\s/.test(text[a])) a += 1;
  while (b > a && /\s/.test(text[b - 1])) b -= 1;
  if (!/[a-z0-9]/i.test(text.slice(a, b))) return null;
  while (letter(text[a]) && letter(text[a - 1])) a -= 1;
  while (letter(text[b - 1]) && letter(text[b])) b += 1;
  return [a, b];
}

/** Where a stretch of the text is after an edit. When it was replaced along with what is around it: all of the new words. null: it is gone. */
export function moved(before, now, [from, to]) {
  let a = 0, b = 0;
  const most = Math.min(before.length, now.length);
  while (a < most && before[a] === now[a]) a += 1;
  while (b < most - a && before.at(-1 - b) === now.at(-1 - b)) b += 1;
  const cut = before.length - b, by = now.length - before.length;       // [a, cut] was replaced
  if (from >= a && to <= cut && !now.slice(a, cut + by).includes('\n')) return whole(now, [a, cut + by]);
  const start = from <= a ? from : from >= cut ? from + by : cut + by, end = to <= a ? to : to >= cut ? to + by : a;
  return start < end ? whole(now, [start, end]) : null;
}

/** Grown word by word until these words are found here and not somewhere earlier. */
export function unique(text, [a, b]) {
  while (find(text, text.slice(a, b))?.[0] < a) {
    if (b < text.length) b = whole(text, [a, b + /^\s*\S+|^\s+/.exec(text.slice(b))[0].length])[1];
    else return [a, b];
  }
  return [a, b];
}

/** The boxes, one per line, that a stretch of the text fills on the page. */
export function boxes(from, to) {
  const range = document.createRange();
  let at = 0, begun = false;
  for (const line of $('#under').children) {
    const walk = document.createTreeWalker(line, NodeFilter.SHOW_TEXT);
    for (let node = walk.nextNode(); node && node.data !== '\u200b'; node = walk.nextNode()) {
      if (!begun && from < at + node.length) { range.setStart(node, from - at); begun = true; }
      if (to <= at + node.length) { range.setEnd(node, to - at); return [...range.getClientRects()].filter(r => r.width); }
      at += node.length;
    }
    at += 1;
  }
  return [];
}
