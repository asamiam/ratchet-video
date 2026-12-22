// The Script tab: plain text to write in, who/section/time beside it, highlights under it, the score, and a chat with Claude.
// The text is one ordinary textarea, so typing, undo, selecting and copying work as anywhere. `.under` holds the same text
// invisibly, to paint highlights and to know how far down each paragraph is.
import { $, $$, ASKS, attempt, bar, capital, clarity, clock, dialog, esc, get, link, post, state } from './lib.js';
import { shelf } from './files.js';
import { start } from './jobs.js';
import { area, find } from './text.js';
import { follow, icons, lit, openAt, relocate, unsaved, visuals } from './visuals.js';

const SECTIONS = ['Hook', 'Intro', 'Problem', 'Story', 'Demo', 'Proof', 'Payoff', 'Why it matters', 'CTA'];
const EVERY_MS = 2500;
let doc = null, typing = null, code;      // code: which version of the page's own files this tab is running

const paragraphs = () => area().value.split('\n').filter(t => t.trim());
const words = text => /^\(.*\)$/.test(text.trim()) ? 0 : (text.toLowerCase().replaceAll('’', "'").match(/[a-z0-9']+/g) || []).length;

/** at: the words to go to. */
export async function script(root, name, at) {
  doc = { ...await get('script', { video: name }), root, saving: Promise.resolve(), turn: 0, replies: new Map() };
  code ??= doc.code;
  root.innerHTML = `<div class="script"><div><div class="box" id="files"></div>
      <div class="box"><div class="row" style="margin-bottom:16px"><b class="num" id="total"></b><span class="mut" id="state" role="status" style="margin-right:auto"></span>
          <button class="btn" id="back" hidden></button><button class="btn" id="older" hidden>Earlier versions</button><button class="btn" id="copy">Copy text</button></div>
        <div id="conflict" role="alert"></div>
        <div class="page"><div class="side" id="side"></div><div class="text"><div class="under" id="under" aria-hidden="true"></div>
          <textarea id="text" spellcheck="true" aria-label="Script" placeholder="Write it the way you'd say it. A new line starts a new paragraph."></textarea>
          <div class="over"><div id="icons"></div><div id="note"></div></div></div></div><div id="loose"></div>
        <datalist id="sections">${SECTIONS.map(s => `<option value="${s}">`).join('')}</datalist></div>
      <div class="box"><h2>Work on it with Claude</h2><ol class="chat" id="chat"></ol><p class="mut" id="heard" role="status"></p><p class="bad" id="unsent" role="alert"></p>
        <textarea id="message" rows="2" aria-label="Message to Claude" placeholder="Make the opening punchier, but keep the joke."></textarea>
        <div class="row" style="margin-top:10px"><button class="btn main" id="say">Send</button><button class="btn" id="ask">Ask for feedback and a score</button></div></div>
    </div><aside id="advice"></aside></div>`;
  area().oninput = typed;
  area().onselect = area().onkeyup = () => { pointAt(); icons(); };
  area().onclick = e => { pointAt(e.clientY); setTimeout(icons); };       // a click lets go of the selection only after this
  $('#copy').onclick = copy;
  $('#back').onclick = () => { $('#back').hidden = true; put(doc.before.parts); save(true); };
  $('#older').onclick = older;
  $('#say').onclick = () => say($('#message').value);
  $('#ask').onclick = () => say('Score this and tell me what works and what to improve.');
  $('#message').onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); say(e.target.value); } };
  visuals(doc, { changed: later, redraw: draw, advice, discuss });
  doc.watch = new ResizeObserver(() => { side(); icons(); });
  doc.watch.observe($('#under'));
  put(doc.parts);
  around();
  if (!doc.parts.length) area().focus();
  if (at && !openAt(at)) show(find(area().value, at));
  poll(doc);
}

// -------- the text and what stands beside it ---------------------------------

/** Show these paragraphs, keeping the place in the text. */
function put(parts) {
  const at = area().selectionStart, scroll = scrollY;
  doc.meta = parts.map(({ who, section }) => ({ who, section }));
  doc.was = parts.map(p => p.text);
  area().value = doc.was.join('\n\n');
  if (document.activeElement === area()) area().setSelectionRange(at, at);
  relocate();
  draw();
  scrollTo(scrollX, scroll);
}

/** Carry who and section over an edit: paragraphs before and after it keep theirs, new ones take after what they came from. */
function carry(now) {
  const { was, meta } = doc, known = new Map(was.map((t, i) => [t, meta[i]]));
  let a = 0, b = 0;
  while (a < Math.min(was.length, now.length) && was[a] === now[a]) a += 1;
  while (b < Math.min(was.length, now.length) - a && was.at(-1 - b) === now.at(-1 - b)) b += 1;
  const old = meta.slice(a, meta.length - b);
  doc.meta = now.map((text, i) => {
    if (i < a) return meta[i];
    if (i >= now.length - b) return meta[i - now.length + meta.length];
    return { ...(known.get(text) || old[Math.min(i - a, old.length - 1)] || { who: 'me', section: meta[a - 1]?.section || '' }) };
  });
  doc.was = now;
}

function typed() {
  carry(paragraphs());
  follow(doc.text, area().value);
  draw();
  later();
}
function later() {
  clearTimeout(typing);
  $('#state').textContent = '';
  typing = setTimeout(save, 600);
}

/** Everything to highlight: {id, at: [from, to], look}. Later ones are painted over earlier ones.
 * A weak mark whose words have a suggestion shows that card, not one of its own (doc.covered). */
function spots() {
  const text = area().value, out = [];
  const fixes = doc.suggestions.map((s, i) => ({ id: `s${i}`, at: find(text, s.quote), look: 'fix' })).filter(s => s.at);
  doc.covered = new Set();
  doc.marks.forEach((m, i) => {
    const at = find(text, m.quote), to = at && m.to && find(text, m.to, at[1]), its = [at, to].filter(Boolean), weak = m.strength === 1;
    const fix = weak && fixes.find(s => its.some(x => x[0] < s.at[1] && s.at[0] < x[1]));
    if (fix) doc.covered.add(i);
    for (const x of its) out.push({ id: fix ? fix.id : `m${i}`, at: x, look: weak ? 'weak' : 'good' });
  });
  return [...out.sort((a, b) => (a.look === 'weak') - (b.look === 'weak')), ...fixes];
}

function draw() {
  const ids = () => doc.spots?.map(s => s.id).join(), were = ids();
  doc.spots = spots();
  const aged = doc.shown && were !== ids();
  const text = doc.text = area().value, look = new Array(text.length).fill('');
  for (const s of doc.spots) look.fill(s.look, ...s.at);
  const seen = lit();
  if (seen) look.fill('seen', ...seen);
  let at = 0;
  $('#under').innerHTML = text.split('\n').map(line => {
    let html = '', i = at;
    const end = at + line.length;
    while (i < end) {
      let j = i;
      while (j < end && look[j] === look[i]) j += 1;
      html += look[i] ? `<mark class="${look[i]}">${esc(text.slice(i, j))}</mark>` : esc(text.slice(i, j));
      i = j;
    }
    at = end + 1;
    return `<div ${line.trim() ? 'data-p' : ''}>${html || '\u200b'}</div>`;
  }).join('');
  side();
  // a card is out of date the moment its words change, and back if you undo. Only now: it measures the text drawn above
  if (aged) advice(); else icons();
  const all = paragraphs(), count = all.reduce((n, t) => n + words(t), 0);
  $('#total').textContent = `About ${clock(count / doc.pace)}, ${count} words`;
}

function side() {
  if (!doc?.root.isConnected || $('#side').contains(document.activeElement)) return;
  const texts = paragraphs(), earlier = doc.before && new Set(doc.before.parts.map(p => p.text));
  let t = 0;
  $('#side').innerHTML = $$('#under [data-p]').map((p, i) => {
    const m = doc.meta[i], s = words(texts[i]) / doc.pace, from = t, clip = doc.cut?.lines.find(l => l.quote && texts[i].includes(l.quote));
    const when = s ? `${clock(t)}, ${Math.max(1, Math.round(s))}s` : clip ? 'Edit' : '';
    t += s;
    return `<div data-i="${i}" style="top:${p.offsetTop - $('#under').offsetTop}px" ${earlier && !earlier.has(texts[i]) ? `class="new" title="Changed since ${doc.before.at}"` : ''}>
      <button class="who ${m.who}" title="${m.who === 'me' ? 'You say this' : 'A clip plays'}. Click to change." aria-label="Paragraph ${i + 1}: ${m.who}">[${m.who}]</button>
      <input list="sections" value="${esc(m.section)}" class="${i && doc.meta[i - 1].section === m.section ? 'again' : ''}" placeholder="Section" aria-label="Section of paragraph ${i + 1}">
      ${clip ? `<a class="num" href="${esc(link(doc.name, 'edit', doc.cut.ver, clip.name))}" title="Open this part in the edit">${when}</a>` : `<span class="num" title="Starts at about ${clock(from)}">${when}</span>`}</div>`;
  }).join('');
  $$('#side [data-i]').forEach(row => {
    const m = doc.meta[row.dataset.i];
    $('button', row).onclick = e => { m.who = m.who === 'me' ? 'video' : 'me'; e.currentTarget.blur(); side(); later(); };
    $('input', row).oninput = e => { m.section = e.target.value; later(); };
    $('input', row).onblur = () => setTimeout(side);
  });
}

// -------- saving, and changes that come from Claude --------------------------

/** One save after the other. replace: overwrite what someone else wrote meanwhile (the server keeps a copy). */
function save(replace = false) {
  clearTimeout(typing);
  typing = null;
  const mine = doc, texts = paragraphs(), parts = texts.map((text, i) => ({ ...mine.meta[i], text }));
  mine.turn += 1;
  mine.saving = mine.saving.then(async () => {
    try {
      const { changes, arrived } = unsaved(mine);
      const done = await post('script', { video: mine.name, parts, base: mine.base, replace: replace === true, visuals: changes });
      arrived();
      if (done.saved) mine.base = done.base;
      if (mine !== doc || !$('#state')) return;
      $('#state').textContent = done.saved ? 'Saved' : '';
      if (!done.saved) conflict();
    } catch (e) {
      if (mine === doc && $('#state')) $('#state').textContent = `Not saved: ${e.message}`;
    } finally { mine.turn += 1; }
    if (replace === true) await look(mine).catch(() => {});     // what was replaced can now be put back
  });
  return mine.saving;
}

function conflict() {
  if (doc.clash) return;
  doc.clash = true;
  $('#conflict').innerHTML = `<div class="card"><p><b>Claude changed the script while you were typing.</b> Whichever you don't pick is kept, and you can put it back.</p>
    <div class="row"><button class="btn main" id="mine">Keep mine</button><button class="btn" id="theirs">Use Claude's</button></div></div>`;
  const settle = () => { doc.clash = false; $('#conflict').innerHTML = ''; };
  $('#mine').onclick = () => { settle(); $('#back').hidden = true; save(true); };
  $('#theirs').onclick = async () => {
    const { root, name } = doc;
    clearTimeout(typing);
    typing = null;
    await script(root, name);
  };
}

async function poll(mine) {
  while (mine === doc && mine.root.isConnected) {
    await new Promise(r => setTimeout(r, EVERY_MS));
    await look(mine).catch(() => {});
  }
  mine.watch.disconnect();
}

/** Ask the server what changed. An answer from before the latest typing or saving is ignored. */
async function look(mine = doc) {
  if (mine !== doc || typing || mine.clash) return;
  if (mine.edits.size) { await save(); return; }      // the last one didn't arrive
  const { turn } = mine, seen = await get('script', { video: mine.name });
  if (mine !== doc || typing || mine.clash || turn !== mine.turn || !mine.root.isConnected) return;
  // Ratchet was updated: load the new page, but not over a message or a note being written
  if (seen.code !== code && !$$('textarea').some(t => t !== area() && t.value.trim())) { location.reload(); return; }
  const rewritten = seen.base !== mine.base, seenAs = d => JSON.stringify([d.visuals, d.marks, d.suggestions, d.before, d.score, d.stale, d.steps, d.flow, d.chat, d.listening, d.waiting, d.files, d.cut]), before = seenAs(mine);
  Object.assign(mine, seen);
  relocate();
  if (rewritten) put(seen.parts);
  if (rewritten || before !== seenAs(seen)) {
    if (!rewritten) draw();
    around();
  }
}

export async function flushScript() {
  if (!doc) return;
  if (typing && area()) save();
  await doc.saving;
}
addEventListener('pagehide', () => {
  if (typing && area()) navigator.sendBeacon?.('/api/script', new Blob([JSON.stringify({ video: doc.name, base: doc.base,
    visuals: unsaved(doc).changes,
    parts: paragraphs().map((text, i) => ({ ...doc.meta[i], text })) })], { type: 'application/json' }));
});

// -------- the chat, the score and the suggestions ----------------------------

function around() {
  const { before } = doc;
  const last = doc.chat.at(-1), list = $('#chat'), today = new Date().toDateString();
  if (list.childElementCount !== doc.chat.length) {
    list.innerHTML = doc.chat.map(m => `<li class="${m.who === 'me' ? 'me' : ''}" title="${esc(new Date(m.at).toLocaleString())}">${m.about ? `<q>${esc(topic(m.about))}</q>` : ''}${esc(m.text)}</li>`).join('');
    list.scrollTop = list.scrollHeight;
  }
  $('#heard').innerHTML = last?.who === 'me' && !doc.waiting ? 'Claude has read this and is working on it.'
    : !doc.listening ? `Claude isn't listening right now. In Claude Code, say: <code>Read my notes</code>${doc.waiting ? '. Your message is waiting for it.' : ''}` : '';
  shelf($('#files'), doc, b => ask(b, PLAN));
  const plan = $('#plan'), planning = waits(PLAN);
  if (plan) { plan.disabled = planning; plan.textContent = planning ? 'Claude is on it' : 'Ask Claude to plan the cut'; }
  $('#older').hidden = !before && !doc.kept;
  $('#back').hidden = !before;
  if (before) $('#back').textContent = `Put back the version from ${new Date(`${before.day}T12:00`).toDateString() === today ? '' : `${before.day.slice(5)} `}${before.at}`;
  advice();
}

/** Sent, and Claude has not answered since. */
const waits = text => doc.chat.findLastIndex(m => m.text === text) > doc.chat.findLastIndex(m => m.who !== 'me');

/** What the script said before, from the first draft on: big and plain, so it can be shown in a video. */
async function older() {
  const { name } = doc;
  await attempt($('#state'), async () => {
    await flushScript();
    const all = await get('versions', { video: name });
    const box = dialog(`<div class="row"><h2 style="margin:0">Earlier versions</h2><select id="which" aria-label="Version">${all.map((v, i) => `<option value="${i}">${i ? '' : 'First draft, '}${esc(v.day)} ${esc(v.at)}</option>`).join('')}</select>
      <form method="dialog" class="push"><button class="btn">Close</button></form></div><div class="old-script" id="was" tabindex="0"></div><div class="row"><button class="btn" id="restore">Put this version back</button><span class="mut">What you have now is kept too.</span></div>`);
    const draft = () => all[$('#which', box).value], text = () => { $('#was', box).innerHTML = draft().parts.map(p => `<p>${esc(p.text)}</p>`).join(''); $('#was', box).scrollTop = 0; };
    $('#which', box).onchange = text;
    text();
    $('#restore', box).onclick = () => { const { parts } = draft(); box.close(); put(parts); save(true); };
  });
}

/** What a suggestion is about. It stays when Claude rewords the suggestion, so a half-written reply stays too. */
const topic = s => s.quote || s.say;

/** Whether a message is about this wording of a suggestion. */
const answers = (m, s) => m.about && ['quote', 'say', 'better'].every(k => (m.about[k] ?? null) === (s[k] ?? null));

/** Whether a message is about what is on screen at these words, however it was worded then. */
const onScreen = (m, v) => m.about?.quote === v.quote && m.about.better == null;

/** What you said, and Claude's answer or that it is coming. */
function said(m) {
  const answer = doc.chat.slice(doc.chat.indexOf(m) + 1).find(x => x.who !== 'me');
  return `<p class="mut"><b>You:</b> ${esc(m.text)}</p>${answer ? `<p><b>Claude:</b> ${esc(answer.text)}</p>`
    : `<p class="sent" role="status">${doc.waiting && !doc.listening ? "Sent, but Claude isn't listening right now. In Claude Code, say: Read my notes" : 'Sent. Claude is working on it, and it changes here by itself.'}</p>`}`;
}

/** Under a card: what was said about it, and the reply you are writing (kept under `key`). */
function replies(id, key, s) {
  const draft = doc.replies.get(key), told = id === 'n' ? doc.chat.filter(m => onScreen(m, s)).slice(-1) : doc.chat.filter(m => answers(m, s));
  return `${told.map(said).join('')}${draft == null ? '' : `<form data-answer="${id}" data-key="${esc(key)}">
      <textarea rows="2" aria-label="Reply to this" placeholder="I like this, but...">${esc(draft)}</textarea><p class="bad" role="alert"></p>
      <div class="row"><button class="btn main">Send</button><button class="btn" type="button">Cancel</button></div></form>`}`;
}

const REWRITE = 'Suggest a rewrite for this.';
const IDEA = 'Suggest what to show here.';
const PLAN = 'My footage is in. Read it against the script and tell me your plan for the cut. Wait for my OK before you cut anything.';
const ROUND = 'Score it again. Read it like a first draft, and give me a fresh round of suggestions. You can replace all of these.';

function reply(id) {
  const key = keyOf(id);
  if (!doc.replies.has(key)) doc.replies.set(key, '');
  advice();
  $(`[data-answer="${id}"] textarea`).focus();
}

/** Whether a message is about words you selected yourself: they come with nothing said about them. */
const chosen = (m, quote) => m.about?.quote === quote && m.about.say == null;

/** Talk about the selected words, in the open card: what was said about them, and a box for more (its text is kept in doc.asking). */
function discuss() {
  const v = doc.asking, told = doc.chat.filter(m => chosen(m, v.quote)).map(said).join('');
  if ($('#told').innerHTML !== told) $('#told').innerHTML = told;
  const box = $('#about'), send = $('#tell');
  box.oninput = () => { v.draft = box.value; };
  box.onkeydown = e => { if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send.click(); } };
  send.onclick = async () => {
    if (send.disabled) return;
    if (!box.value.trim()) { box.focus(); return; }
    send.disabled = true;
    await tell($('#note .bad'), box.value, () => { v.draft = box.value = ''; }, { quote: v.quote, say: null, better: null });
    send.disabled = false;
    if (send.isConnected) box.focus({ preventScroll: true });
  };
}

async function ask(button, text, suggestion) {
  button.disabled = true;
  await tell($('#stuck'), text, () => {}, suggestion);
  button.disabled = false;
}

function answering(form, suggestion) {
  const box = $('textarea', form), send = $('.main', form), about = form.dataset.key, close = () => { doc.replies.delete(about); advice(); };
  box.oninput = () => doc.replies.set(about, box.value);
  box.onkeydown = e => {
    if (e.key === 'Escape') { e.preventDefault(); close(); }
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); form.requestSubmit(); }
  };
  $('[type=button]', form).onclick = close;
  form.onsubmit = async e => {
    e.preventDefault();
    if (send.disabled) return;
    if (!box.value.trim()) { box.focus(); return; }
    send.disabled = true;
    await tell($('.bad', form), box.value, () => doc.replies.delete(about), suggestion);
    send.disabled = false;
  };
}

/** A small button that says what it is when you point at it or tab to it. */
const icon = (sign, name, data) => `<button class="icon" aria-label="${name}" data-tip="${name}" ${data}>${sign}</button>`;

/** What Claude is asked about when a mark is refreshed. */
const asMark = m => ({ quote: m.quote, say: m.why, better: null });

/** The suggestion, mark or visual (n: the open one) a card shows, what Claude is told it is about, and what its half-written reply is kept under. */
const its = id => id === 'n' ? doc.note : ({ s: doc.suggestions, m: doc.marks })[id[0]][id.slice(1)];
const about = id => ({ s: x => x, m: asMark, n: x => ({ quote: x.quote, say: x.show, better: null }) })[id[0]](its(id));
const keyOf = id => id[0] === 's' ? topic(its(id)) : `${its(id).kind}: ${its(id).quote}`;

function advice() {
  const at = document.activeElement, writing = at?.closest?.('[data-answer]'), caret = writing && at.selectionStart != null && [writing.dataset.key, at.selectionStart];
  doc.shown = true;
  const s = doc.score, { judge } = state.data, part = (name, points, most, need) =>
    `<div class="part"><span>${name}</span><span class="bar tick"><i style="width:${100 * points / most}%"></i>${need ? `<u style="left:${100 * need / most}%"></u>` : ''}</span><span class="num right">${Math.round(points)}/${most}</span></div>`;
  const rounding = waits(ROUND);
  const asked = about => doc.chat.some(m => answers(m, about));
  const card = (id, look, quote, to, body, old, about) => `<div class="card ${old ? 'old' : ''}" data-card="${id}">${old ? `<div class="row aged"><p class="mut"><b>Out of date.</b> ${asked(about) ? 'You asked Claude about this.' : 'You have changed these words.'}</p>${asked(about) ? '' : icon('↻', 'Refresh', `data-again="${id}"`)}${icon('×', 'Clear', `data-clear="${id}"`)}</div>` : ''}${quote ? `<button class="quote" title="Show it in the script"><span class="${look}">${esc(quote)}</span>${to ? ` then <span class="${look}">${esc(to)}</span>` : ''}</button>` : ''}${body}</div>`;
  const here = new Set(doc.spots.map(x => x.id)), fixes = doc.suggestions.map((x, i) => ({ ...x, i, old: x.quote && !here.has(`s${i}`) }));
  const marks = doc.marks.map((x, i) => ({ ...x, i, old: !here.has(`m${i}`) })).sort((a, b) => b.strength - a.strength);
  const kind = k => k === 'lost' ? 'Confusing' : ASKS[k] ? `Hook: ${ASKS[k].toLowerCase()}` : capital(k);
  const talk = m => `<div class="row">${m.old || asked(asMark(m)) ? '' : `<button class="btn" data-rewrite="m${m.i}">Suggest a rewrite</button>`}<button class="btn" data-reply="m${m.i}">Reply</button></div>${replies(`m${m.i}`, keyOf(`m${m.i}`), asMark(m))}`;
  const list = some => some.map(m => card(`m${m.i}`, m.strength > 1 ? 'good' : 'weak', m.quote, m.to, `<p class="mut"><b>${esc(kind(m.kind))}.</b> ${esc(m.why)}</p>${m.strength > 1 ? '' : talk(m)}`, m.old, asMark(m))).join('');
  const good = marks.filter(m => m.strength > 1), weak = marks.filter(m => m.strength === 1 && !doc.covered.has(m.i));
  $('#advice').innerHTML = `<div class="box">${s ? `<h2>Hook ${s.hook ?? '–'}/100</h2>${s.hook == null ? '' : Object.entries(ASKS).map(([k, t]) => part(t, s.parts[`hook: ${k}`] || 0, 25)).join('') + clarity(s.parts)}
      <h2 style="margin-top:14px">Story ${s.story}/100, ${esc(s.level)}</h2>${s.ladder.map(r => part(`${esc(r.who)}<br><span class="mut">${esc(r.rung)}</span>`, r.points, 20, r.need)).join('')}${clarity(s.parts, 'story')}
      <p class="mut" style="margin-top:8px">The line on each bar is what that rung needs. Marked by ${esc(s.judge)}.</p>${doc.stale ? `<p class="mut"><b>Out of date.</b> You have changed the words since.</p>` : ''}`
      : '<h2>No score yet</h2><p>Write a draft, then ask for feedback and a score. You get the hook, the story ladder, what works and what to improve.</p>'}
      <p class="bad" id="stuck" role="alert"></p>${judge ? `<button class="btn" id="judge">Score with ${esc(judge)}</button><p class="bad" id="unscored" role="alert"></p>` : ''}</div>
    ${s && doc.steps.length ? `<div class="box"><h2>What would raise the score</h2><ol>${doc.steps.map(t => `<li>${esc(t)}</li>`).join('')}</ol></div>` : ''}
    ${doc.flow.length ? `<div class="box"><h2>Flow</h2><ul>${doc.flow.map(t => `<li>${esc(t)}</li>`).join('')}</ul><p class="mut">Read it out loud. This isn't part of the score.</p></div>` : ''}
    ${s || fixes.length ? `<div class="box"><button class="btn main" id="round" ${rounding ? 'disabled' : ''}>${rounding ? 'New score on its way' : 'Score it again'}</button>
      <p class="mut" style="margin:8px 0 0">Claude reads it like a first draft, then gives you a new score and new suggestions.</p></div>` : ''}
    ${fixes.length ? `<div class="box"><h2><i class="key fix"></i>Suggestions</h2>${fixes.map(x => card(`s${x.i}`, 'fix', x.quote, null, `<p>${esc(x.say)}</p>${x.better ? `<p class="better">${esc(x.better)}</p>` : ''}
      <div class="row">${!x.old && x.better != null && x.quote ? `<button class="btn" data-use="${x.i}">${x.better ? 'Use this' : 'Cut it'}</button>` : ''}<button class="btn" data-reply="s${x.i}">Reply</button>${x.old ? '' : `<button class="btn" data-dismiss="${x.i}">Dismiss</button>`}</div>${replies(`s${x.i}`, keyOf(`s${x.i}`), x)}`, x.old, x)).join('')}</div>` : ''}
    ${weak.length ? `<div class="box"><h2><i class="key weak"></i>There, but weak</h2>${list(weak)}</div>` : ''}
    ${good.length ? `<div class="box"><h2><i class="key good"></i>What is working</h2>${list(good)}</div>` : ''}`;
  const heard = doc.chat.findLastIndex(m => m.who !== 'me'), open = doc.chat.slice(heard + 1);
  doc.asked = v => open.some(m => onScreen(m, v));
  icons();
  if (doc.note) $('#talk').innerHTML = replies('n', keyOf('n'), about('n'));
  if (doc.asking) discuss();
  const again = caret && $$('[data-answer]').find(f => f.dataset.key === caret[0]);
  if (again) { const box = $('textarea', again); box.focus({ preventScroll: true }); box.setSelectionRange(caret[1], caret[1]); }
  if ($('#judge')) $('#judge').onclick = async () => { await flushScript(); await attempt($('#unscored'), () => start('score', { video: doc.name, script: true }, () => look())); };
  $$('[data-card] .quote').forEach(b => { b.onclick = () => select(b.parentElement.dataset.card); });
  if ($('#round')) $('#round').onclick = e => ask(e.target, ROUND);
  $$('[data-again]').forEach(b => { b.onclick = () => ask(b, `I changed these words. Refresh this ${b.dataset.again[0] === 'm' ? 'mark' : 'suggestion'}.`, about(b.dataset.again)); });
  $$('[data-rewrite]').forEach(b => { b.onclick = () => ask(b, REWRITE, about(b.dataset.rewrite)); });
  $$('[data-clear]').forEach(b => { b.onclick = () => (b.dataset.clear[0] === 'm' ? clear : dismiss)(its(b.dataset.clear)); });
  $$('[data-reply]').forEach(b => { b.onclick = () => reply(b.dataset.reply); });
  if (doc.note) $('#idea').onclick = e => doc.note.show.trim() ? reply('n') : ask(e.target, IDEA, about('n'));
  $$('[data-answer]').forEach(form => answering(form, about(form.dataset.answer)));
  $$('[data-dismiss]').forEach(b => { b.onclick = () => dismiss(doc.suggestions[b.dataset.dismiss]); });
  $$('[data-use]').forEach(b => { b.onclick = () => use(doc.suggestions[b.dataset.use]); });
}

function select(id) {
  if (show(doc.spots.findLast(s => s.id === id)?.at)) light(id);
}

/** Select a stretch of the script and bring it into view. */
function show(at) {
  if (!at) return false;
  const [a, b] = at;
  area().focus({ preventScroll: true });
  area().setSelectionRange(a, b);
  const line = area().value.slice(0, a).split('\n').length - 1;
  $('#under').children[line].scrollIntoView({ block: 'center', behavior: 'smooth' });
  return true;
}
const light = id => $$('[data-card]').forEach(c => c.classList.toggle('on', c.dataset.card === id));

/** The highlight the caret is in shows its card: beside the line you clicked (y), or just in view when you got there by key. */
function pointAt(y) {
  const at = area().selectionStart, hit = doc.spots.findLast(s => s.at[0] <= at && at < s.at[1]);
  light(hit?.id);
  const card = hit && $(`[data-card=${hit.id}]`);
  if (card && y != null && getComputedStyle($('#advice')).position === 'sticky') beside(card, y);
  else card?.scrollIntoView({ block: 'nearest' });
}

/** Scroll the right side until the card's top is at y, with room added above or below when it can't scroll that far. */
function beside(card, y) {
  const list = $('#advice'), box = list.getBoundingClientRect();
  list.style.paddingTop = list.style.paddingBottom = '';
  // a tall card moves up as far as it needs to be seen whole
  const top = Math.max(box.top, Math.min(y - 14, innerHeight - card.offsetHeight - 12));
  const by = card.getBoundingClientRect().top + list.scrollTop - top;
  if (by < 0) list.style.paddingTop = `${-by}px`;
  const short = by + innerHeight - 24 - list.scrollHeight;      // 24: its margins, as in the style sheet
  if (by > 0 && short > 0) list.style.paddingBottom = `${short}px`;
  list.scrollTo({ top: Math.max(0, by), behavior: 'smooth' });
}

async function drop(list, one, path, sent) {
  doc[list] = doc[list].filter(x => x !== one);
  doc.turn += 1;
  draw();
  advice();
  await post(path, { video: doc.name, ...sent }).catch(() => {});
  doc.turn += 1;
}
const dismiss = suggestion => drop('suggestions', suggestion, 'dismiss', { suggestion });
const clear = mark => drop('marks', mark, 'clear', { mark });

function use(suggestion) {
  const at = find(area().value, suggestion.quote);
  if (!at) return;
  area().focus();
  area().setSelectionRange(...at);
  // the old command, because it is the only one that keeps the browser's own undo
  if (!document.execCommand(suggestion.better ? 'insertText' : 'delete', false, suggestion.better)) { area().setRangeText(suggestion.better); typed(); }
  dismiss(suggestion);
}

async function say(text) {
  if (!text.trim()) { $('#message').focus(); return; }
  await tell($('#unsent'), text, () => { if (text === $('#message').value) $('#message').value = ''; });
}

/** Send Claude a message, about one suggestion or the whole script. One that didn't go stays where it was typed. */
const tell = (problem, text, sent, about) => attempt(problem, async () => {
  await flushScript();
  if (doc.clash) throw new Error('choose which version to keep first');
  await post('say', { video: doc.name, text, about });
  sent();
  doc.turn += 1;
  await look();
});

/** Paragraphs only: as real paragraphs for a document, as plain text anywhere else. */
async function copy() {
  const texts = paragraphs(), as = (type, text) => ({ [type]: new Blob([text], { type }) });
  await attempt($('#state'), async () => {
    await navigator.clipboard.write([new ClipboardItem({ ...as('text/plain', texts.join('\n\n')), ...as('text/html', texts.map(t => `<p>${esc(t)}</p>`).join('')) })]);
    $('#state').textContent = 'Copied';
  });
}
