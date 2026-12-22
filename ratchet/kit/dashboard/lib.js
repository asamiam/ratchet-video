// Shared by every view: the data, talking to the server, and small pieces of markup.
export const main = document.getElementById('main');
export const $ = (query, root = main) => root.querySelector(query);
export const $$ = (query, root = main) => [...root.querySelectorAll(query)];

export const state = { data: null, platform: 'All', sort: 'posted', span: 3 };
export const video = name => state.data.videos.find(v => v.name === name);

const ENTITIES = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
/** Safe inside markup. Everything that didn't come from this code goes through here. */
export const esc = text => String(text ?? '').replace(/[&<>"']/g, c => ENTITIES[c]);
export const count = n => n == null ? '–' : Math.round(n).toLocaleString();
export const times = x => x == null ? '–' : `${x.toFixed(1)}x`;
export const percent = x => x == null ? '–' : `${Math.round(x)}%`;
export const capital = s => s[0].toUpperCase() + s.slice(1);
export const clock = s => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, '0')}`;
export const ASKS = { topic: 'Topic is clear', you: 'Speaks to you', turn: 'Surprise', wait: 'Open question' };     // what a hook is scored on
/** What confusing words took off the hook or the story. Nothing for scores from before clarity counted. */
export const clarity = (parts, of = 'hook') => { const p = parts[`${of}: clarity`]; return p == null ? '' : `<div class="part"><span>Confusing words</span><span class="mut">${p ? 'taken off' : 'none'}</span><span class="num right">${Math.round(p)}</span></div>`; };
export const day = iso => new Date(`${iso}T12:00`).toLocaleDateString('en', { month: 'short', day: 'numeric' });
export const addDays = (iso, n) => new Date(Date.parse(`${iso}T00:00Z`) + n * 864e5).toISOString().slice(0, 10);
export const total = (rows, key) => rows.reduce((t, r) => t + (r[key] || 0), 0);
export const bar = (value, most = 100) => `<span class="bar"><i style="width:${Math.min(100, 100 * value / most)}%"></i></span>`;
/** The address of a video's tab. at: the clip (Edit) or the words (Script) to go to. */
export const link = (name, tab = 'edit', ver, at) => `#v/${encodeURIComponent(name)}/${tab}${ver || at ? `/${ver || ''}` : ''}${at ? `/${encodeURIComponent(at)}` : ''}`;

async function answer(response) {
  const data = await response.json().catch(() => ({ error: 'the server stopped answering' }));
  if (!response.ok) throw new Error(data.error);
  return data;
}
export const get = async (path, query = {}) => answer(await fetch(`/api/${path}?${new URLSearchParams(query)}`));
export const post = async (path, data) =>
  answer(await fetch(`/api/${path}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data) }));
export async function reload() { state.data = await get('overview'); }

export const box = document.getElementById('dialog');
/** Open the dialog. A <button value="no"> in a form closes it. */
export function dialog(html) {
  box.innerHTML = html;
  box.showModal();
  return box;
}
box.addEventListener('close', () => { box.innerHTML = ''; });
/** Run an action, showing what went wrong in `where` instead of losing it. */
export async function attempt(where, action) {
  where.textContent = '';
  try { return await action(); } catch (e) { where.textContent = capital(e.message); }
}

const tip = document.getElementById('tip');
/** Everything with data-tip shows it on hover. */
export function tips() {
  for (const e of $$('[data-tip]')) {
    e.onmousemove = m => { tip.textContent = e.dataset.tip; tip.style.cssText = `display:block;left:${Math.min(m.clientX + 12, innerWidth - 220)}px;top:${m.clientY - 30}px`; };
    e.onmouseleave = () => { tip.style.display = 'none'; };
  }
}
