// Is it working? What you make videos for, counted per day, beside the days you posted.
import { $, addDays, attempt, box, count, day, dialog, esc, main, post, reload, state, tips, total } from './lib.js';

let site = null, tagged = null;

/** What a measure adds up to in `n` days from `from`: {count, days it has numbers for}. */
export function after(measure, from, n) {
  let sum = 0, days = 0;
  for (let i = 0; i < n; i++) {
    const d = addDays(from, i);
    if (measure.first && d >= measure.first && d <= measure.last) { sum += measure.days[d] || 0; days++; }
  }
  return { count: days ? sum : null, days };
}

export const sinceDay = (days, first) => Object.entries(days).reduce((t, [d, n]) => t + (d >= first ? n : 0), 0);

/** [origin, count] from `from` on, for `n` days (or all of them), most first. */
export function cameFrom(measure, from, n = Infinity) {
  return Object.entries(measure.origins || {}).map(([name, days]) => [name, n === Infinity ? sinceDay(days, from) : after({ ...measure, days }, from, n).count || 0])
    .filter(([, c]) => c).sort((a, b) => b[1] - a[1]);
}

/** The measure that counts as leads (leads = "..." in ratchet.toml), once it has numbers. */
export const leadsMeasure = () => state.data.measures.find(m => m.name === state.data.leads && m.first);

function originTable(m, first, earlier) {
  const all = Object.keys(m.origins || {}), now = cameFrom(m, first), was = Object.fromEntries(cameFrom(m, addDays(first, -30), 30));
  if (!all.length) return '';
  const list = [...now, ...Object.keys(was).filter(o => !now.some(([name]) => name === o)).map(o => [o, 0])], top = list.slice(0, 12), rest = list.slice(12);
  const row = (name, a, b) => `<tr><td>${name}</td><td class="right num">${count(a)}</td><td class="right num">${earlier ? count(b) : '–'}</td></tr>`;
  return `<h3 style="margin:16px 0 6px">Where they came from</h3><div class="scroll"><table><thead><tr><th>From</th><th class="right">Since your first video</th><th class="right">30 days before</th></tr></thead><tbody>
    ${top.map(([o, n]) => row(esc(o), n, was[o] || 0)).join('')}
    ${rest.length ? row(`<span class="mut">${rest.length} more</span>`, rest.reduce((t, [, n]) => t + n, 0), rest.reduce((t, [o]) => t + (was[o] || 0), 0)) : ''}</tbody></table></div>`;
}

function chart(m, posts, first, today) {
  const start = addDays(first, -14), n = Math.min(400, Math.round((Date.parse(today) - Date.parse(start)) / 864e5) + 1);
  const days = [...Array(n)].map((_, i) => addDays(start, i)), top = Math.max(1, ...days.map(d => m.days[d] || 0));
  const W = 900, H = 120, w = (W - 34) / n, x = i => 30 + i * w, h = v => (H - 44) * v / top, every = Math.ceil(n / 7);
  const bars = days.map((d, i) => {
    const v = m.days[d] || 0, names = posts.filter(p => p.posted === d).map(p => p.name), known = d >= m.first && d <= m.last;
    return `${v ? `<rect x="${x(i) + 1}" y="${H - 34 - h(v)}" width="${Math.max(1, w - 2)}" height="${h(v)}" rx="${Math.min(3, w / 4)}" fill="var(--accent)"/>` : ''}
      ${names.length ? `<path d="M${x(i) + w / 2} ${H - 30}l5 8h-10z" fill="var(--ink)"/>` : ''}
      <rect x="${x(i)}" y="0" width="${w}" height="${H}" fill="transparent" data-tip="${day(d)}: ${known ? count(v) : 'no number'}${names.length ? `. Posted ${esc(names.join(', '))}` : ''}"/>`;
  }).join('');
  return `<div class="scroll"><svg viewBox="0 0 ${W} ${H}" style="min-width:640px" role="img" aria-label="${esc(m.name)} per day, with the days you posted marked">
    <text x="0" y="14">${count(top)}</text><text x="0" y="${H - 30}">0</text><line x1="30" x2="${W}" y1="${H - 34}" y2="${H - 34}" stroke="var(--line)"/>${bars}
    ${days.map((d, i) => i % every ? '' : `<text x="${x(i)}" y="${H - 4}">${day(d)}</text>`).join('')}</svg></div>`;
}

export function working() {
  const { data, span } = state, posts = data.videos.filter(v => v.posted).sort((a, b) => a.posted < b.posted ? 1 : -1);
  const first = posts.at(-1)?.posted, counted = first ? data.measures.filter(m => m.first) : [];
  const before = m => after(m, addDays(first, -30), 30);
  const since = m => sinceDay(m.days, first);
  const measure = m => `<div class="box"><div class="row"><h2 style="margin:0">${esc(m.name)}</h2><span class="mut">from ${esc(m.from)}</span></div>
    ${m.problem ? `<p style="margin-top:10px">${esc(m.problem)}</p>` : first ? `<div class="totals" style="margin:12px 0"><div><b>${count(since(m))}</b>since your first video</div>
      <div><b>${before(m).days === 30 ? count(before(m).count) : '–'}</b>in the 30 days before it</div></div>${chart(m, posts, first, data.today)}<p class="mut" style="margin-top:8px">Triangles mark the days you posted.</p>${originTable(m, first, before(m).days === 30)}`
      : `<p style="margin-top:10px">${count(Object.values(m.days).reduce((a, b) => a + b, 0))} in all. Publish a video to see what changes.</p>`}</div>`;
  const shared = v => posts.filter(p => p !== v && Math.abs(Date.parse(p.posted) - Date.parse(v.posted)) / 864e5 < span).map(p => p.name).join(', ');
  const counts = (m, v) => { const n = after(m, v.posted, span); return `${count(n.count)}${n.count != null && n.days < span ? ` <span class="mut">(${n.days} of ${span} days)</span>` : ''}${
    cameFrom(m, v.posted, span).slice(0, 3).map(([o, c]) => `<div class="mut">${esc(o)} ${count(c)}</div>`).join('')}`; };
  main.innerHTML = `<div class="row"><h1>Is it working?</h1><button class="btn main push" id="add">Add a measure</button></div>
    <p style="margin:8px 0 16px">Views aren't the point by themselves. Count whatever you make videos for, and see what happens after each post.</p>
    ${data.measures.map(measure).join('') || '<div class="box"><p>Nothing to count yet. Add sales, subscribers, bookings, or anything else you have a number for each day.</p></div>'}
    ${counted.length ? `<div class="box scroll"><div class="row" style="margin-bottom:8px"><h2 style="margin:0">After each video</h2><label class="push mut">Count <select id="span">${
      [[1, 'the day it posted'], [3, '3 days from posting'], [7, '7 days from posting']].map(([k, t]) => `<option value="${k}" ${k === span ? 'selected' : ''}>${t}</option>`).join('')}</select></label></div>
      <table><thead><tr><th>Video</th><th>Posted</th>${data.results ? '<th class="right">Views</th>' : ''}${counted.map(m => `<th class="right">${esc(m.name)}</th>`).join('')}<th>Shares those days with</th></tr></thead><tbody>
      ${posts.map(v => `<tr><td><b>${esc(v.name)}</b></td><td class="num">${day(v.posted)}</td>${data.results ? `<td class="right num">${v.platforms.length ? count(total(v.platforms, 'views')) : '–'}</td>` : ''}
        ${counted.map(m => `<td class="right num">${counts(m, v)}</td>`).join('')}<td class="mut">${esc(shared(v)) || '–'}</td></tr>`).join('')}
      <tr><td class="mut">Usual before you posted videos</td><td></td>${data.results ? '<td></td>' : ''}${counted.map(m => `<td class="right num">${before(m).days === 30 ? (before(m).count / 30 * span).toFixed(1) : '–'}</td>`).join('')}<td></td></tr></tbody></table>
      <p class="mut" style="margin-top:10px">This shows what happened after a post, not what the post caused. When two videos share days, the same count shows for both.</p></div>` : ''}
    <div class="box"><h2>Bring your own numbers</h2><p>If a tool you use can give you a number for each day, it can show up here. That covers site analytics, a shop, a mailing list or a spreadsheet.</p>
      <ol><li><b>Type or paste them</b> with Add a measure.</li><li><b>Point to a CSV file</b>, or <b>give a command</b> that prints them, in your workspace's <code>ratchet.toml</code>:
        <pre style="margin-top:8px">[measures]\nSales = "exports/sales.csv"\nVisits = "python visits.py"</pre></li></ol>
      <p>Every way uses the same format, one day per line:</p><pre>2026-12-01, 14\n2026-12-02, 9</pre>
      <p>To see where they came from, add it at the end and use a line for each:</p><pre>2026-12-01, 9, tiktok.com\n2026-12-01, 5, newsletter</pre>
      <p class="mut">Commands run on this computer when you press Refresh numbers, so any password or key stays with your command. Not sure how to get them out of your tool? Ask Claude to write the command for you.</p></div>
    ${posts.length ? `<div class="box"><h2>Links that show which video sent someone</h2><p>Use a different link in each post, and your site's analytics can count visits per video and platform.</p>
      <div class="row" style="margin-bottom:10px"><label>Your site <input id="site" style="width:260px" placeholder="example.com"></label>
        <label>Video <select id="tagged">${posts.map(p => `<option ${p.name === tagged ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}</select></label></div>
      <div class="scroll"><table><tbody id="links"></tbody></table></div><p class="mut" style="margin-top:10px">Links in Instagram and TikTok captions can't be clicked. Put those in your profile link while the video is new.</p></div>` : ''}`;
  $('#add').onclick = add;
  if ($('#span')) $('#span').onchange = e => { state.span = +e.target.value; working(); };
  if (posts.length) {
    $('#site').value = site ??= data.site;
    $('#site').oninput = e => { site = e.target.value; links(posts); };
    $('#tagged').onchange = e => { tagged = e.target.value; links(posts); };
    links(posts);
  }
  tips();
}

const slug = s => s.toLowerCase().replace(/[^\p{L}\p{N}]+/gu, '-').replace(/^-|-$/g, '');

function links(posts) {
  const known = new Set(posts.flatMap(p => p.platforms.map(x => x.platform)));
  const platforms = known.size ? [...known] : ['TikTok', 'Instagram', 'Facebook', 'YouTube', 'X'], address = site.trim();
  $('#links').innerHTML = !address ? '<tr><td class="mut">Type your site to get the links.</td></tr>' : platforms.map(p => {
    let url;
    try { url = new URL(/^https?:\/\//.test(address) ? address : `https://${address}`); } catch { return ''; }
    url.searchParams.set('utm_source', slug(p));
    url.searchParams.set('utm_campaign', slug($('#tagged').value));
    return `<tr><td>${esc(p)}</td><td><code>${esc(url.href)}</code></td></tr>`;
  }).join('') || '<tr><td class="bad">That is not a web address.</td></tr>';
}

function add() {
  dialog(`<h2>Add a measure</h2><form class="fields"><label>What are you counting?<input name="name" required maxlength="60" placeholder="Newsletter subscribers"></label>
    <label>One day per line: date, number<textarea name="text" rows="7" placeholder="2026-12-01, 14&#10;2026-12-02, 9"></textarea></label>
    <label class="mut">Or fill that in from a CSV file<input type="file" accept=".csv,text/csv,text/plain"></label>
    <p class="mut">Adding to a measure you already have updates the days you give and keeps the rest.</p><p class="bad" role="alert"></p>
    <div class="row"><button class="btn" type="button" id="cancel">Cancel</button><button class="btn main push">Add measure</button></div></form>`);
  const form = $('form', box);
  $('#cancel', box).onclick = () => box.close();
  $('[type=file]', box).onchange = async e => { if (e.target.files[0]) form.text.value = await e.target.files[0].text(); };
  form.onsubmit = e => {
    e.preventDefault();
    attempt($('.bad', box), async () => {
      await post('measure', { name: form.name.value.trim(), text: form.text.value });
      await reload();
      box.close();
      working();
    });
  };
}
