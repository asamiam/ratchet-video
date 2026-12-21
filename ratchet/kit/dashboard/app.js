// The page: which view the address asks for, and the header.
import { $, $$, box, count, dialog, esc, get, link, main, reload, state, total, video } from './lib.js';
import { check, start } from './jobs.js';
import { list, results, score, tracks } from './videos.js';
import { clips, edit, flush, forget } from './editor.js';
import { dropInto, files } from './files.js';
import { flushScript, script } from './script.js';
import { working } from './working.js';

const VIEWS = { videos: list, clips, working, tracks };
let turn = 0;

async function show() {
  const mine = ++turn, [view, ...rest] = location.hash.slice(1).split('/').map(decodeURIComponent);
  dropInto(null);
  await flush();
  await flushScript();
  await reload();
  if (mine !== turn) return;      // the address changed again meanwhile
  document.getElementById('tracks-link').hidden = !state.data.results;
  const at = view === 'v' ? 'videos' : view in VIEWS ? view : 'videos';
  $$('nav a', document).forEach(a => a.setAttribute('aria-current', a.hash === `#${at}`));
  if (view === 'v') await one(...rest); else await VIEWS[at]();
}

async function one(name, tab, asked, at) {
  const v = video(name);
  if (!v) { main.innerHTML = '<h1>No such video</h1><p><a href="#videos">All videos</a></p>'; return; }
  const ver = v.versions.includes(asked) ? asked : v.ver, tabs = { ...((v.script || !v.posted) && { script: 'Script' }), files: 'Files', ...(ver && { edit: 'Edit' }), score: 'Score', ...(state.data.results && v.posted && { results: 'Results' }) };
  const on = tab in tabs ? tab : 'script' in tabs ? 'script' : 'files';
  const about = [v.score && `Hook ${v.score.hook ?? '–'}, story ${v.score.story}, ${v.score.level}`, v.platforms.length && `${count(total(v.platforms, 'views'))} views`].filter(Boolean).join(', ');
  main.innerHTML = `<div class="row"><a class="btn" style="color:inherit;text-decoration:none" href="#videos">All videos</a><h1>${esc(name)}</h1><span class="mut">${esc(about)}</span></div>
    <div class="row" style="margin:14px 0">${Object.entries(tabs).map(([k, t]) => `<a class="tab" href="${esc(link(name, k, ver))}" aria-current="${k === on}">${t}</a>`).join('')}
      ${on === 'edit' && v.versions.length > 1 ? `<label class="push mut">Version <select id="ver">${v.versions.map(x => `<option ${x === ver ? 'selected' : ''}>${esc(x)}</option>`).join('')}</select></label>` : ''}</div>
    <div id="tab"></div>`;
  const root = $('#tab');
  dropInto(name);
  if ($('#ver')) $('#ver').onchange = e => { location.hash = link(name, 'edit', e.target.value); };
  if (on === 'edit') await edit(root, name, ver, at);
  else if (on === 'script') await script(root, name, at);
  else if (on === 'files') await files(root, name);
  else if (on === 'score') score(root, v, ver ? (await get('video', { video: name, ver })).feedback : { quotes: {}, steps: [] });
  else results(root, v);
}

function connections() {
  const { data } = state;
  dialog(`<h2>Connections</h2>
    <p><b>Your own measures: ${data.measures.length || 'none yet'}.</b> <a href="#working" id="to-measures">See how to add one</a></p>
    <p><b>Tetra: ${data.tetra ? 'connected' : 'not connected'}.</b> Optional. If you log your views and retention in <a href="https://tetraseneca.com" target="_blank" rel="noreferrer">Tetra</a>, they can show beside your scores.</p>
    ${data.tetra ? '<p class="mut">Refresh numbers reads your goals again. It never changes them.</p>' : `<ol><li>Install <code>tetra-cli</code> and run <code>tetra-cli auth login --stdin</code>. It keeps your key; this page never sees it.</li>
      <li>Name your two goals in the workspace's <code>ratchet.toml</code>:<pre style="margin-top:8px">[tetra]\nviews = "Social Media > Audience"\nretention = "Social Media > Retention"</pre></li><li>Restart the dashboard and press Refresh numbers.</li></ol>`}
    <p><b>Scoring: ${data.judge ? `${esc(data.judge)} on this computer` : 'ask Claude'}.</b>${data.judge ? '' : ' To get a Score button, name a local Ollama model in ratchet.toml: <code>[score] judge = "..."</code>'}</p>
    <form method="dialog"><button class="btn main">Close</button></form>`);
  $('#to-measures', box).onclick = () => box.close();
}

const guarded = () => show().catch(e => { main.innerHTML = `<h1>Something went wrong</h1><p>${esc(e.message)}</p><p>Is <code>ratchet dashboard</code> still running?</p>`; });
addEventListener('hashchange', guarded);
document.getElementById('connect').onclick = connections;
document.getElementById('refresh').onclick = () => start('refresh', {}, () => { forget(); guarded(); }).catch(e => { document.getElementById('job').textContent = e.message; });
guarded().then(check).catch(() => {});
