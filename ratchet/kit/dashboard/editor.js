// One video's Edit tab, and the library of clips to use again.
import { $, $$, attempt, capital, clock, dialog, esc, get, link, main, post } from './lib.js';
import { start } from './jobs.js';
import { called, sign } from './visuals.js';

let library = null;     // every clip of every finished video; asked for once per page load
let now = null;         // the video being edited: what the server said, plus unsaved edits
let following = 0;

const clipCard = (c, i) => `<button class="clip" data-clip="${i}" title="${esc(c.said)}"><img src="${esc(c.img)}" alt="" loading="lazy">
  <span><b>${esc(c.video)}</b> ${c.len}s. ${esc(c.said) || 'No words'}</span></button>`;
const search = (list, text) => {
  const words = text.toLowerCase().split(/\s+/).filter(Boolean);
  return list.filter(c => words.every(w => `${c.said} ${c.video}`.toLowerCase().includes(w)));
};
const allClips = async () => (library ??= await get('clips'));
export const forget = () => { library = null; };

export async function clips() {
  const all = await allClips();
  main.innerHTML = `<h1>Clips</h1><p class="mut" style="margin:6px 0 14px">Every line of every finished video. Click one to watch it, or add it to a video from that video's Edit tab.</p>
    <input type="search" id="find" placeholder="Search what was said" aria-label="Search what was said" style="width:min(340px,100%)">
    <p class="mut" id="found" role="status" style="margin-top:10px"></p><div class="clips" id="grid"></div>`;
  const draw = () => {
    const found = search(all, $('#find').value);
    $('#found').textContent = `${found.length} ${found.length === 1 ? 'clip' : 'clips'}`;
    $('#grid').innerHTML = found.map(clipCard).join('');
    $$('[data-clip]').forEach(b => { b.onclick = () => watch(found[b.dataset.clip]); });
  };
  $('#find').oninput = draw;
  draw();
}

/** Play one clip in a dialog, with an optional button under it. */
function watch(clip, action) {
  const box = dialog(`<h2>${esc(clip.video)}</h2><video controls playsinline src="${esc(clip.film)}"></video><p style="margin-top:10px">${esc(clip.said) || 'No words'}</p>
    <p class="bad" role="alert"></p><div class="row"><button class="btn" id="close">Close</button>${action ? '<button class="btn main push" id="use">Add to this video</button>' : ''}</div>`);
  const film = $('video', box);
  film.onloadedmetadata = () => { film.currentTime = clip.out; film.play().catch(() => {}); };
  film.ontimeupdate = () => { if (film.currentTime >= clip.out + clip.len) { film.pause(); film.ontimeupdate = null; } };
  $('#close', box).onclick = () => box.close();
  if (action) $('#use', box).onclick = () => attempt($('.bad', box), async () => { await action(clip); box.close(); });
}

// -------- the editor --------------------------------------------------------

const line = name => now.lines.find(l => l.name === name);
const natural = () => now.lines.map(l => l.name);
const isReused = name => name in (now.changes.reused || {});

/** at: the clip to go to. */
export async function edit(root, name, ver, at) {
  now = { ...await get('video', { video: name, ver }), root };
  const saved = now.changes;
  now.removed = new Set(saved.removed || []);
  now.notes = { ...saved.notes };
  // the server's order already places lines added to the script since; without it (a broken cut) use what was saved
  now.order = now.now ? Object.keys(now.now) : natural().filter(n => !now.removed.has(n));
  now.saving = Promise.resolve();
  root.innerHTML = `<div class="editor">
    <div><div class="box film">${now.film ? `<video id="film" controls playsinline preload="metadata" src="${esc(now.film)}"></video>` : '<p class="mut">Not rendered yet.</p>'}
        <div class="about"><div class="strip" id="strip"></div><p class="mut num" id="length"></p><p id="stale"></p><p class="bad" id="wrong" role="alert"></p>
          ${now.editable ? '<div class="row"><button class="btn main" id="render">Render</button><button class="btn" id="undo">Undo all edits</button></div>'
            : '<p class="mut">This video was made without a script file (edit/video.py), so its clips can be watched, reused and commented on, but not rearranged.</p>'}</div></div>
      <ol class="lines" id="lines"></ol><div id="out"></div></div>
    <aside><div class="box"><h2>Notes for Claude</h2>
        <textarea id="note" rows="4" aria-label="Notes about the whole video" placeholder="About the whole video. The middle drags.">${esc(now.notes[''] || '')}</textarea>
        <div class="row" style="margin-top:10px"><button class="btn main" id="send">Send notes</button><span class="mut" id="noted"></span></div><p id="sent" role="status" style="margin-top:8px"></p></div>
      ${now.editable ? `<div class="box"><h2>Reuse a clip</h2><input type="search" id="find" placeholder="Search what was said" aria-label="Search clips to reuse" style="width:100%">
        <div class="shelf"><div class="clips" id="shelf"></div></div></div>` : ''}</aside></div>`;
  if (now.problem) $('#wrong').textContent = now.problem;
  $('#note').oninput = e => note('', e.target.value);
  $('#send').onclick = sendNotes;
  strip();
  noted();
  if (now.editable) {
    $('#undo').onclick = undoAll;
    $('#render').onclick = render;
    $('#find').oninput = shelf;
    shelf();
  }
  draw();
  follow();
  const there = at && $$('.line').find(li => li.dataset.line === at);
  if (there) {
    there.classList.add('on');
    there.scrollIntoView({ block: 'nearest' });
    if ($('#film') && line(at).out != null) $('#film').currentTime = line(at).out + 0.01;
  }
}

function draw() {
  const kept = now.order.map(line).filter(Boolean), left = now.lines.filter(l => now.removed.has(l.name));
  $('#lines').innerHTML = kept.map((l, i) => row(l, i, kept.length)).join('');
  $('#out').innerHTML = left.length ? `<h2 style="margin:16px 0 10px">Left out</h2><ol class="lines">${left.map(l => row(l)).join('')}</ol>` : '';
  const seconds = now.now ? Object.values(now.now).reduce((a, b) => a + b, 0) : now.lines.reduce((t, l) => t + l.len, 0);
  $('#length').textContent = `${kept.length} clips, ${clock(seconds)}`;
  $('#stale').textContent = !now.rendered ? 'This is the last render. Your edits show after you render again.' : now.editable ? 'Up to date with your edits.' : '';
  if ($('#undo')) $('#undo').disabled = !edited();
  for (const li of $$('.line')) wire(li, li.dataset.line);
}

const edited = () => now.removed.size || Object.keys(now.changes.reused || {}).length || natural().some((n, i) => now.order[i] !== n);

function row(l, i, of) {
  const gone = i == null, n = esc(l.name);
  const from = isReused(l.name) ? ` from ${esc(now.changes.reused[l.name].video)}` : '';
  const at = l.out == null ? '' : `${clock(l.out)}, `;
  return `<li class="line ${gone ? 'gone' : ''}" data-line="${n}"><div class="row head">${gone ? '' : `<b class="n">${i + 1}</b>`}<span class="mut">${at}<span class="num">${(now.now?.[l.name] ?? l.len).toFixed(1)}s</span></span>
      <span class="mut push">${esc(isReused(l.name) ? 'reused' : l.name)}${from}</span></div>
    <button class="frames" data-do="play" ${l.out == null || !now.film ? 'disabled title="Not in the last render"' : 'title="Play from here"'} aria-label="Play ${n}">${l.imgs.map(src => `<img src="${esc(src)}" alt="" loading="lazy">`).join('')}</button>
    <div class="said">${esc(l.words.map(w => w[0]).join(' ')) || '<span class="mut">No words</span>'}</div>
    ${l.quote ? `<div class="planned">${l.visuals.map(v => `<a href="${esc(link(now.name, 'script', '', v.quote))}" title="Open it in the script"><span class="visual ${esc(v.kind)}">${sign(v.kind)}</span><span>${esc(called(v))}</span></a>`).join('') || `<a href="${esc(link(now.name, 'script', '', l.quote))}">Show in the script</a>`}</div>` : ''}
    <textarea data-do="note" rows="2" placeholder="Note for Claude" aria-label="Note for Claude about ${n}">${esc(now.notes[l.name] || '')}</textarea>
    ${now.editable ? `<div class="tools">${gone ? '<button class="btn" data-do="back">Put back</button>' : `<button class="btn" data-do="up" aria-label="Move ${n} earlier" title="Move earlier" ${i ? '' : 'disabled'}>←</button>
      <button class="btn" data-do="down" aria-label="Move ${n} later" title="Move later" ${i < of - 1 ? '' : 'disabled'}>→</button><button class="btn push" data-do="remove" aria-label="Remove ${n}" ${of > 1 ? '' : 'disabled'}>Remove</button>`}</div>` : ''}</li>`;
}

const play = l => { const film = $('#film'); if (film && l.out != null) { film.currentTime = l.out + 0.01; film.play().catch(() => {}); } };

/** The clips of the finished video as a strip, each as wide as it is long. */
function strip() {
  const inFilm = now.film ? now.lines.filter(l => l.out != null).sort((a, b) => a.out - b.out) : [];
  $('#strip').innerHTML = inFilm.map(l => `<button data-seg="${esc(l.name)}" style="flex:${l.len}" title="${esc(l.words.map(w => w[0]).join(' ') || l.name)}" aria-label="Play ${esc(l.name)}"></button>`).join('');
  $$('[data-seg]').forEach(b => { b.onclick = () => play(line(b.dataset.seg)); });
}

function noted() {
  const n = Object.values(now.notes).filter(x => x.trim()).length;
  $('#noted').textContent = n ? `${n} ${n === 1 ? 'note' : 'notes'}` : '';
}

async function sendNotes() {
  const { name, ver } = now, says = $('#sent');
  says.className = 'bad';
  if (typing) save();
  await now.saving;
  if ($('#wrong')?.textContent) return;     // the save was refused, and says so
  await attempt(says, async () => {
    const done = await post('send', { video: name, ver });
    says.className = '';
    says.innerHTML = done.listening ? 'Sent. Claude has them.' : `Saved, but Claude isn't listening right now. Tell it: <code>Read my notes on ${esc(name)}</code>`;
  });
}

function wire(li, name) {
  const l = line(name), on = (what, event, run) => $$(`[data-do=${what}]`, li).forEach(e => { e[event] = run; });
  on('play', 'onclick', () => play(l));
  on('note', 'oninput', e => note(name, e.target.value));
  on('up', 'onclick', () => move(name, -1));
  on('down', 'onclick', () => move(name, 1));
  on('remove', 'onclick', () => change(() => { now.order = now.order.filter(n => n !== name); now.removed.add(name); }));
  on('back', 'onclick', () => change(() => {
    now.removed.delete(name);
    const before = natural().slice(0, natural().indexOf(name)).findLast(n => now.order.includes(n));
    now.order.splice(before ? now.order.indexOf(before) + 1 : 0, 0, name);
  }));
}

function move(name, by) {
  const at = now.order.indexOf(name);
  change(() => { now.order.splice(at, 1); now.order.splice(at + by, 0, name); });
  const again = $$('.line').find(li => li.dataset.line === name), button = $(`[data-do=${by < 0 ? 'up' : 'down'}]`, again);
  (button.disabled ? $(`[data-do=${by < 0 ? 'down' : 'up'}]`, again) : button).focus();
}

function change(edits) {
  edits();
  now.rendered = false;
  draw();
  save();
}

let typing;
function note(name, text) {
  if (text.trim()) now.notes[name] = text; else delete now.notes[name];
  $('#sent').textContent = '';
  noted();
  clearTimeout(typing);
  typing = setTimeout(save, 500);
}

/** Send every edit, one save after the other. What the server refuses is put back to what it last accepted. */
function save() {
  clearTimeout(typing);
  typing = null;
  const mine = now, order = edited() ? { order: mine.order } : {};
  const changes = mine.editable ? { ...order, removed: [...mine.removed], notes: { ...mine.notes } } : { notes: { ...mine.notes } };
  mine.saving = mine.saving.then(async () => {
    try {
      const done = await post('changes', { video: mine.name, ver: mine.ver, changes: structuredClone(changes) });
      mine.changes = done.changes;
      if (done.now) mine.now = done.now;
      if (mine === now && $('#wrong')) { $('#wrong').textContent = ''; lengths(); }
    } catch (e) {
      if (mine !== now || !$('#wrong')) return;
      await edit(mine.root, mine.name, mine.ver);
      $('#wrong').textContent = `That change wasn't saved. ${capital(e.message)}`;
    }
  });
  return mine.saving;
}

/** New lengths after a save, without redrawing what is being typed in. */
function lengths() {
  if (!now.now) return;
  for (const li of $$('.line:not(.gone)')) $('.num', li).textContent = `${(now.now[li.dataset.line] ?? 0).toFixed(1)}s`;
  $('#length').textContent = `${now.order.length} clips, ${clock(Object.values(now.now).reduce((a, b) => a + b, 0))}`;
}

/** Save what is still being typed: called before leaving the page or the video. */
export async function flush() { if (typing) save(); if (now) await now.saving; }
addEventListener('pagehide', () => {
  if (typing) navigator.sendBeacon?.('/api/changes', new Blob([JSON.stringify({ video: now.name, ver: now.ver,
    changes: { ...now.changes, reused: undefined, notes: now.notes } })], { type: 'application/json' }));
});

function undoAll() {
  const box = dialog(`<h2>Undo all edits?</h2><p>The lines go back to how the script file has them. Reused clips are taken out. Your notes stay.</p>
    <div class="row"><button class="btn" id="keep">Keep my edits</button><button class="btn main push" id="sure">Undo all edits</button></div>`);
  $('#keep', box).onclick = () => box.close();
  $('#sure', box).onclick = async () => {
    box.close();
    await flush();
    await post('changes', { video: now.name, ver: now.ver, changes: { notes: now.notes } });
    await edit(now.root, now.name, now.ver);
  };
}

async function render() {
  await flush();
  const { root, name, ver } = now;
  await attempt($('#wrong'), () => start('render', { video: name, ver }, () => {
    forget();
    if (now.root === root && root.isConnected) edit(root, name, ver);
  }));
}

async function shelf() {
  const { root, name, ver } = now, all = (await allClips()).filter(c => c.video !== name);
  if (!root.isConnected || !$('#shelf')) return;
  const found = search(all, $('#find').value).slice(0, 40);
  $('#shelf').innerHTML = found.map(clipCard).join('') || '<p class="mut">No clip says that.</p>';
  $$('[data-clip]').forEach(b => { b.onclick = () => watch(found[b.dataset.clip], async c => {
    await flush();
    await post('reuse', { video: name, ver, from: c.video, from_ver: c.ver, n: c.n });
    await edit(root, name, ver);
    $$('.line').at(-1).scrollIntoView({ block: 'center' });
  }); });
}

/** Mark the line that is playing. */
function follow() {
  cancelAnimationFrame(following);
  const film = $('#film');
  if (!film) return;
  let last = null;
  const tick = () => {
    if (!film.isConnected) return;
    const t = film.currentTime, at = now.lines.filter(l => l.out != null && l.out <= t + 0.02).sort((a, b) => b.out - a.out)[0];
    for (const li of $$('.line')) li.classList.toggle('on', !!at && li.dataset.line === at.name && t > 0);
    for (const b of $$('[data-seg]')) b.classList.toggle('on', !!at && b.dataset.seg === at.name);
    if (at?.name !== last && !film.paused && document.activeElement?.tagName !== 'TEXTAREA') $('.line.on')?.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    last = at?.name;
    following = requestAnimationFrame(tick);
  };
  tick();
}
