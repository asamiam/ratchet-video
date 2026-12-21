// Files of a video: what is in its folders, and dropping more in from any of its tabs.
import { $, $$, attempt, capital, dialog, esc, get, link } from './lib.js';

const KINDS = {
  footage: ['Footage', 'What you recorded: camera or screen.'],
  resources: ['Clips and pictures', "Anything from somewhere else: other people's clips, images, music."],
};
const size = n => n > 1e9 ? `${(n / 1e9).toFixed(1)} GB` : n > 1e6 ? `${Math.round(n / 1e6)} MB` : `${Math.max(1, Math.round(n / 1e3))} KB`;
let target = null, over = null, shown = null, queue = Promise.resolve(), left = 0;

/** Which video a dropped file goes to. null: this page takes none. */
export const dropInto = name => { target = name; hide(); };

export async function files(root, name) {
  const found = await get('files', { video: name });
  shown = { root, name };
  root.innerHTML = `<p class="mut">Drop files anywhere on this video's pages, or choose them here. They are copied: your originals stay where they are.</p>
    <div class="two">${Object.entries(KINDS).map(([kind, [title, about]]) => `<div class="box"><div class="row"><h2 style="margin:0">${title}</h2>
      <button class="btn push" data-pick="${kind}">Choose files</button><input type="file" multiple hidden data-files="${kind}" aria-label="${title}"></div><p class="mut" style="margin-top:6px">${about}</p>
      ${found[kind].length ? `<table>${found[kind].map(f => `<tr><td style="white-space:normal;overflow-wrap:anywhere">${esc(f.name)}</td><td class="right num mut">${size(f.size)}</td></tr>`).join('')}</table>` : '<p>Nothing yet.</p>'}</div>`).join('')}</div>`;
  $$('[data-pick]', root).forEach(b => { b.onclick = () => $(`[data-files=${b.dataset.pick}]`, root).click(); });
  $$('[data-files]', root).forEach(i => { i.onchange = () => { add(name, i.dataset.files, [...i.files]); i.value = ''; }; });
}

const SOUND = /\.(wav|mp3|m4a|aac)$/i, PICTURE = /\.(jpe?g|png|webp|gif|heic)$/i;
const at = (path, video, kind, f) => `/${path}?${new URLSearchParams({ video, kind, name: f.name, v: f.v })}`;

/** The Script tab's row of files. One that is in the cut opens the edit at its clip, any other one plays here. */
export function shelf(root, { name, files: found, cut }, ask) {
  const all = Object.keys(KINDS).flatMap(kind => found[kind].map(f => ({ ...f, kind, clip: cut?.lines.find(l => l.file === `${kind}/${f.name}`)?.name })));
  const html = `<div class="row"><h2 style="margin:0">Footage and clips</h2><span class="mut" style="margin-right:auto">${all.length ? '' : 'Drop files anywhere on this page.'}</span>
      <button class="btn" id="choose">Choose files</button><input type="file" multiple hidden id="chosen" aria-label="Footage">${cut ? `<a class="btn main" href="${esc(link(name, 'edit', cut.ver))}">Open the edit</a>` : found.footage.length ? '<button class="btn main" id="plan"></button>' : ''}</div>
    ${all.length ? `<div class="thumbs">${all.map((f, i) => `<button class="clip" data-file="${i}" title="${esc(f.name)}. ${f.clip ? 'Open it in the edit' : 'Play it'}.">${SOUND.test(f.name) ? '<b class="still">Sound</b>' : `<img class="still" src="${esc(at('still', name, f.kind, f))}" alt="" loading="lazy">`}
      <span>${esc(f.name)}<br><i class="mut">${f.clip ? 'In the edit' : f.kind === 'footage' ? 'Footage' : 'Clip or picture'}</i></span></button>`).join('')}</div>` : ''}`;
  if (root.shows !== html) {
    root.innerHTML = root.shows = html;
    $('#choose', root).onclick = () => $('#chosen', root).click();
    $('#chosen', root).onchange = e => { add(name, 'footage', [...e.target.files]); e.target.value = ''; };
    $$('[data-file]', root).forEach(b => { b.onclick = () => { const f = all[b.dataset.file]; if (f.clip) location.hash = link(name, 'edit', cut.ver, f.clip); else look(name, f, cut); }; });
    $$('img', root).forEach(i => { i.onerror = () => i.replaceWith(Object.assign(document.createElement('b'), { className: 'still', textContent: 'No picture' })); });
    if ($('#plan', root)) $('#plan', root).onclick = e => ask(e.target);
  }
}

function look(name, f, cut) {
  const src = esc(at('file', name, f.kind, f)), box = dialog(`<h2>${esc(f.name)}</h2>${PICTURE.test(f.name) ? `<img src="${esc(/heic$/i.test(f.name) ? at('still', name, f.kind, f) : at('file', name, f.kind, f))}" alt="">` : SOUND.test(f.name) ? `<audio controls autoplay src="${src}"></audio>` : `<video controls autoplay playsinline src="${src}"></video>`}
    <p class="mut" style="margin-top:10px">${cut ? 'This one is not in the edit yet.' : 'Nothing is cut yet, so this is the file as you recorded it.'}</p><p class="bad" role="alert"></p><form method="dialog"><button class="btn">Close</button></form>`);
  const plays = $('video, audio', box);
  if (plays) plays.onerror = () => { $('.bad', box).textContent = "This browser can't play this kind of file. It can still be used in the edit."; };
}

// -------- dropping -----------------------------------------------------------

const hasFiles = e => [...e.dataTransfer?.types || []].includes('Files');
function hide() { over?.remove(); over = null; }

addEventListener('dragenter', e => {
  if (!hasFiles(e) || !target || over) return;
  over = document.createElement('div');
  over.id = 'drop';
  over.innerHTML = Object.entries(KINDS).map(([kind, [title, about]]) => `<div data-kind="${kind}"><h1>${title}</h1><p>${about}</p></div>`).join('');
  document.body.append(over);
});
addEventListener('dragover', e => {
  if (!hasFiles(e)) return;
  e.preventDefault();       // or the browser opens the file in place of this page
  const at = e.target.closest?.('[data-kind]');
  e.dataTransfer.dropEffect = at ? 'copy' : 'none';
  if (over) $$('[data-kind]', over).forEach(z => z.classList.toggle('on', z === at));
});
addEventListener('dragleave', e => { if (!e.relatedTarget) hide(); });
addEventListener('drop', e => {
  if (!hasFiles(e)) return;
  e.preventDefault();
  const kind = e.target.closest?.('[data-kind]')?.dataset.kind, dropped = [...e.dataTransfer.files];
  hide();
  if (kind && target) add(target, kind, dropped);
});

// -------- copying ------------------------------------------------------------

/** Copy files in one after the other, saying how far it is in the corner of any page. */
function add(name, kind, list) {
  const box = document.getElementById('copying') || Object.assign(document.createElement('div'), { id: 'copying', className: 'box' });
  if (!left) {
    box.innerHTML = '<p id="now" role="status"></p><p class="bad" id="failed"></p><button class="btn" id="hide" hidden>Close</button>';
    $('#hide', box).onclick = () => box.remove();
    document.body.append(box);
  }
  left += list.length;
  const now = $('#now', box), failed = $('#failed', box), done = {};
  for (const file of list) {
    queue = queue.then(async () => {
      const why = document.createElement('span');
      await attempt(why, async () => {
        const there = (await get('files', { video: name }))[kind].some(f => f.name === file.name && f.size === file.size);
        const at = there ? { kind } : await copy(name, kind, file, p => { now.textContent = `Copying ${file.name}, ${p}%${left > 1 ? `. ${left - 1} more after it.` : ''}`; });
        if (there) throw new Error(`already there: ${file.name}`);
        done[at.kind] = (done[at.kind] || 0) + 1;
      });
      if (why.textContent) failed.textContent += `${why.textContent}. `;
      left -= 1;
      if (left) return;
      now.textContent = Object.entries(done).map(([k, n]) => `${n} added to ${KINDS[k][0].toLowerCase()}.`).join(' ');
      $('#hide', box).hidden = false;
      if (shown?.root.isConnected && shown.name === name) await files(shown.root, name).catch(() => {});
    });
  }
}

/** fetch can't say how far an upload is, so this one is an XMLHttpRequest. */
const copy = (video, kind, file, progress) => new Promise((resolve, reject) => {
  const ask = new XMLHttpRequest(), fail = text => reject(new Error(capital(text)));
  ask.open('POST', `/api/upload?${new URLSearchParams({ video, kind, name: file.name, modified: file.lastModified })}`);
  ask.setRequestHeader('Content-Type', 'application/octet-stream');
  ask.responseType = 'json';
  ask.upload.onprogress = e => progress(Math.floor(100 * e.loaded / e.total));
  ask.onload = () => { if (ask.status === 200) resolve(ask.response); else fail(ask.response?.error || `refused: ${file.name}`); };
  ask.onerror = () => fail(`could not copy ${file.name} (is it a video, picture or sound file?)`);
  progress(0);
  ask.send(file);
});
addEventListener('beforeunload', e => { if (left) e.preventDefault(); });
