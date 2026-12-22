// What is on screen while you talk: an icon above the words it goes with. Click one to read or change it, right under its words.
// Select words to add one there, or to ask Claude about them. Icons keep to their words while you edit around them.
import { $, $$, esc, link } from './lib.js';
import { area, boxes, find, moved, unique, whole } from './text.js';

const KINDS = {
  animation: ['Animation', 'What do we see, and what moves on which word?', '<path d="M8 1 9.8 6.2 15 8 9.8 9.8 8 15 6.2 9.8 1 8 6.2 6.2z" fill="currentColor"/>'],
  recording: ['Screen recording', 'Which screen, and what do you press?', '<rect x="1" y="2.5" width="14" height="11" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/><circle cx="8" cy="8" r="2.8" fill="currentColor"/>'],
  clip: ['Clip', 'Which video or picture, and from when?', '<rect x="1" y="2.5" width="14" height="11" rx="2" fill="none" stroke="currentColor" stroke-width="1.6"/><path d="M6.3 5.2v5.6L11 8z" fill="currentColor"/>'],
};
export const sign = kind => `<svg viewBox="0 0 16 16" aria-hidden="true">${KINDS[kind][2]}</svg>`;
export const called = v => `${KINDS[v.kind][0]}: ${v.show || 'no idea yet'}`;
let doc, hooks, places, drawn;

/** doc.visuals is what the page shows; doc.edits holds, for each one changed here, what the server last had (null: nothing). */
export function visuals(page, { changed, redraw, advice, discuss }) {
  [doc, hooks, places, drawn] = [page, { changed, redraw, advice, discuss }, new WeakMap(), ''];
  Object.assign(doc, { edits: new Map(), note: null, asking: null, pointed: null });
  $('.script').onpointerdown = e => { if ((doc.note || doc.asking && !doc.asking.draft.trim()) && !e.target.closest('#note, [data-visual], #advice')) close(); };
  $('#icons').onmouseover = $('#icons').onfocusin = e => point(doc.visuals[e.target.closest('[data-visual]')?.dataset.visual]);
  $('#icons').onmouseleave = $('#icons').onfocusout = () => point(null);
}

function point(v) {
  if (doc.pointed === (v || null)) return;
  doc.pointed = v || null;
  hooks.redraw();
}

function place(v) {
  if (!places.has(v)) places.set(v, find(area().value, v.quote));
  return places.get(v);
}

/** The words to light up: of the icon you point at, or else of the card that is open. */
export const lit = () => { const v = doc.pointed || doc.note || doc.asking; return v && place(v); };

const touch = v => { if (!doc.edits.has(v)) doc.edits.set(v, { ...v }); };
function pin(v, at) {
  const text = area().value, [a, b] = unique(text, at);
  places.set(v, [a, b]);
  v.quote = text.slice(a, b).replace(/\s+/g, ' ');
}

/** After an edit in the text, every icon goes along with its words. One whose words are gone comes back if they do. */
export function follow(before, now) {
  for (const v of doc.visuals) {
    const was = places.has(v) ? places.get(v) : find(before, v.quote), to = was ? moved(before, now, was) : find(now, v.quote);
    const same = to && find(now, v.quote, to[0]), at = same && same[1] <= to[1] ? same : to;
    if (was && at && before.slice(...was) !== now.slice(...at)) {
      touch(v);
      v.quote = now.slice(...at).replace(/\s+/g, ' ');
    }
    places.set(v, at);
  }
}

/** The text was replaced, or new ones came in: look their words up again, and keep the open one open. */
export function relocate() {
  places = new WeakMap();
  doc.pointed = null;
  const { note } = doc;
  if (!note || doc.visuals.includes(note)) return;
  const same = JSON.stringify(note);
  const at = doc.visuals.findIndex(v => JSON.stringify(v) === same);
  if (at >= 0) { doc.visuals[at] = note; return; }        // the open card goes on with the one it has
  doc.note = doc.visuals.find(v => v.quote === note.quote) || null;
  if (doc.note) card(); else $('#note').innerHTML = '';
}

/** What to send with the next save, and what to do when it has arrived. */
export function unsaved(page) {
  const now = v => page.visuals.includes(v) ? { ...v } : null;
  for (const v of page.edits.keys()) if (page === doc && now(v) && places.get(v)) pin(v, places.get(v));
  const sent = [...page.edits].map(([v, was]) => ({ v, was, now: now(v) }));
  return { changes: sent.map(({ was, now }) => ({ was, now })).filter(c => c.was || c.now), arrived: () => sent.forEach(s => {
    if (JSON.stringify(s.now) === JSON.stringify(now(s.v))) page.edits.delete(s.v); else page.edits.set(s.v, s.now);
  }) };
}

// -------- on the page --------------------------------------------------------

/** Put the icons, the button to add one and the open card where their words are now. */
export function icons() {
  if (!doc?.root.isConnected) return;
  const layer = $('#icons').getBoundingClientRect(), text = area().value, last = {};
  const found = doc.visuals.map((v, i) => ({ v, i, at: place(v) }));
  const chosen = doc.note || doc.asking ? null : whole(text, [area().selectionStart, area().selectionEnd]);
  let html = '';
  if (chosen && area().selectionStart < area().selectionEnd) {
    const box = boxes(...chosen).at(-1);
    if (box) html += `<div class="picked" role="group" aria-label="The selected words" style="right:${Math.max(0, layer.right - Math.max(box.right, layer.left + 210))}px;top:${box.bottom - layer.top + 4}px"><button id="add">${sign('animation')} Add visual</button><button id="discuss">Ask Claude</button></div>`;
  }
  for (const { v, i, at } of found.filter(x => x.at).sort((x, y) => x.at[0] - y.at[0])) {
    const box = boxes(...at)[0];
    if (!box) continue;
    const top = Math.round(box.top - layer.top) - 18, left = Math.max(box.left - layer.left, last.top === top ? last.left + 22 : 0);
    Object.assign(last, { top, left });
    html += `<button class="visual ${v.kind} ${v.show ? '' : 'empty'} ${doc.asked?.(v) ? 'asked' : ''}" data-visual="${i}" style="left:${Math.min(left, layer.width - 18)}px;top:${top}px" aria-label="${esc(called(v))}${doc.asked?.(v) ? '. Claude is working on it' : ''}" aria-expanded="${v === doc.note}">${sign(v.kind)}</button>`;
  }
  const loose = found.filter(x => !x.at);
  $('#loose').innerHTML = loose.length ? `<div class="box"><h2>These lost their words</h2><p class="mut">Select the words one belongs to, then press Put it there.</p>${loose.map(({ v, i }) =>
    `<div class="row"><span class="visual ${v.kind}">${sign(v.kind)}</span><span>${esc(called(v))}</span><button class="btn" data-put="${i}">Put it there</button><button class="btn" data-drop="${i}">Remove</button></div>`).join('')}<p class="bad" role="alert"></p></div>` : '';
  $$('[data-put]').forEach(b => { b.onclick = () => put(doc.visuals[b.dataset.put]); });
  $$('[data-drop]').forEach(b => { b.onclick = () => remove(doc.visuals[b.dataset.drop]); });
  if (html !== drawn) {
    const held = document.activeElement?.closest?.('#icons [data-visual]')?.dataset.visual;
    $('#icons').innerHTML = drawn = html;
    if (held) $(`#icons [data-visual="${held}"]`)?.focus({ preventScroll: true });
    if ($('#add')) { $('#add').onclick = add; $('#discuss').onclick = talk; }
    $$('#icons [data-visual]').forEach(b => { b.onclick = () => { const v = doc.visuals[b.dataset.visual]; if (v === doc.note) close(); else open(v); }; });
  }
  const shown = doc.note || doc.asking, under = shown && place(shown) && boxes(...place(shown)), box = under?.at(-1);
  if (box) {
    const left = Math.max(0, Math.min(under.length > 1 ? 0 : box.left - layer.left, layer.width - $('#note').offsetWidth));
    $('#note').style.cssText = `left:${left}px;top:${box.bottom - layer.top + 6}px`;
  }
}

function changed() {
  hooks.changed();
  hooks.redraw();
}

function add() {
  const at = whole(area().value, [area().selectionStart, area().selectionEnd]), v = { quote: '', kind: 'animation', show: '' };
  doc.visuals.push(v);
  doc.edits.set(v, null);
  pin(v, at);
  open(v);
  hooks.changed();
}

/** Ask Claude about the selected words, right under them. */
function talk() {
  const text = area().value, [a, b] = unique(text, whole(text, [area().selectionStart, area().selectionEnd]));
  const v = doc.asking = { quote: text.slice(a, b).replace(/\s+/g, ' '), draft: '' };
  places.set(v, [a, b]);
  $('#note').innerHTML = `<div class="card" role="group" aria-label="Ask Claude about these words"><div class="row"><b>Ask Claude about this</b><button class="icon push" id="shut" aria-label="Close">×</button></div>
    <div id="told"></div><textarea id="about" rows="3" aria-label="Message about these words" placeholder="Move this next to..., make it shorter, what do you think?"></textarea>
    <p class="bad" role="alert"></p><div class="row"><button class="btn main" id="tell">Send</button></div></div>`;
  $('#shut').onclick = close;
  $('#note').onkeydown = e => { if (e.key === 'Escape') close(); };
  hooks.discuss();
  hooks.redraw();
  $('#about').focus({ preventScroll: true });
  $('#note').scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}

function put(v) {
  const from = area().selectionStart, to = area().selectionEnd, at = from < to && whole(area().value, [from, to]);
  if (!at) { $('#loose [role=alert]').textContent = 'Select some words in the script first.'; return; }
  touch(v);
  pin(v, at);
  changed();
}

function remove(v) {
  touch(v);
  doc.visuals = doc.visuals.filter(x => x !== v);
  if (doc.note === v) close();
  changed();
}

function open(v) {
  doc.asking = null;
  doc.note = v;
  doc.pointed = null;
  card();
  hooks.redraw();
  $('#show').focus({ preventScroll: true });
  $('#note').scrollIntoView({ block: 'nearest', behavior: 'smooth' });
}

/** Open the one on these words. false: there is none. */
export function openAt(quote) {
  const v = doc.visuals.find(x => x.quote === quote);
  if (!v || !place(v)) return false;
  open(v);
  $('#note').scrollIntoView({ block: 'center' });
  return true;
}

function close() {
  const v = doc.note;
  doc.note = doc.asking = null;
  $('#note').innerHTML = '';
  hooks.redraw();
  $(`#icons [data-visual="${doc.visuals.indexOf(v)}"]`)?.focus({ preventScroll: true });
  doc.pointed = null;
  hooks.redraw();
}

function card() {
  const v = doc.note, clip = doc.cut?.lines.find(l => l.visuals.includes(v.quote));
  $('#note').innerHTML = `<div class="card" role="group" aria-label="On screen here"><div class="row">${Object.entries(KINDS).map(([k, [name]]) =>
    `<button class="tab" data-kind="${k}" aria-pressed="${k === v.kind}"><span class="visual ${k}">${sign(k)}</span>${name}</button>`).join('')}<button class="icon push" id="shut" aria-label="Close">×</button></div>
    <textarea id="show" rows="3" aria-label="What is on screen" placeholder="${KINDS[v.kind][1]}">${esc(v.show)}</textarea>
    <div class="row"><button class="btn" id="idea"></button><button class="btn" id="remove">Remove</button>${clip ? `<a class="btn" href="${esc(link(doc.name, 'edit', doc.cut.ver, clip.name))}">See it in the edit</a>` : ''}</div><div id="talk"></div></div>`;
  const label = () => { $('#idea').textContent = v.show.trim() ? 'Ask Claude to change it' : 'Ask Claude for an idea'; };
  label();
  $$('[data-kind]').forEach(b => { b.onclick = () => {
    touch(v);
    v.kind = b.dataset.kind;
    $$('[data-kind]').forEach(x => x.setAttribute('aria-pressed', x === b));
    $('#show').placeholder = KINDS[v.kind][1];
    changed();
  }; });
  $('#show').oninput = e => { touch(v); v.show = e.target.value; label(); changed(); };
  $('#note').onkeydown = e => { if (e.key === 'Escape' && !e.defaultPrevented) close(); };
  $('#shut').onclick = close;
  $('#remove').onclick = () => remove(v);
  hooks.advice();
}
