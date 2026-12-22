// The list of videos, and one video's Score and Results.
import { $, $$, ASKS, attempt, bar, capital, clarity, clock, count, day, dialog, esc, link, main, percent, post, state, times, tips, total } from './lib.js';
import { start } from './jobs.js';
import { after, cameFrom, leadsMeasure, sinceDay } from './working.js';

const LEVELS = ['Not a story yet', 'Reporter', 'Magician', 'Fortune Teller', 'Architect', 'Maestro'];
const ABOUT = { Facts: 'What happened, in order', Hooks: 'Lean them one way, snap them back', Stakes: 'Why it matters to the viewer',
  'Arcs and loops': 'Tension released, questions kept open', Signature: 'Only you would tell it this way' };
const SORTS = { posted: 'Newest', leads: 'Leads', views: 'Views', usual: 'Against your usual', stayed: 'Stayed past 3s', hook: 'Hook score', story: 'Story score', ladder: 'Story ladder' };
const NEED_RESULTS = ['views', 'usual', 'stayed'];

const median = values => {
  const v = values.slice().sort((a, b) => a - b);
  return v.length ? (v[(v.length - 1) >> 1] + v[v.length >> 1]) / 2 : null;
};

/** A video's numbers on the chosen platform, or over all of them. null: it isn't there. */
function numbers(v) {
  const all = state.platform === 'All', rows = v.platforms.filter(p => all || p.platform === state.platform);
  if (!rows.length) return all ? { views: null, likes: null } : null;
  const views = total(rows, 'views');
  if (all) return { views, likes: total(rows, 'likes'), usual: v.usual.views, stayed: v.usual['stayed past 3s'] };
  const everyone = state.data.videos.flatMap(x => x.platforms.filter(p => p.platform === state.platform && p.views).map(p => p.views));
  return { views, likes: total(rows, 'likes'), usual: everyone.length > 2 ? views / median(everyone) : null, stayed: rows[0].past3s };
}

const pips = ladder => `<span class="pips" role="img" aria-label="${ladder.filter(r => r.state === 'reached').length} of 5 rungs">${ladder.map(r =>
  `<i class="${r.state}" title="${esc(r.who)}: ${esc(r.rung.toLowerCase())} ${Math.round(r.points)}/20"></i>`).join('')}</span>`;

const scoreCells = s => s
  ? `<td class="num">${s.hook == null ? '–' : s.hook + bar(s.hook)}</td><td class="num">${s.story}${bar(s.story)}</td><td>${pips(s.ladder)}${esc(s.level)}</td>`
  : '<td>–</td><td>–</td><td class="mut">Not scored</td>';

/** Leads in the days after a post. Sites that send people aren't split by platform, so only with all platforms shown. */
const leads = v => { const m = leadsMeasure(); return m && state.platform === 'All' ? after(m, v.posted, state.span) : null; };

function leadsCell(v) {
  const n = leads(v), from = cameFrom(leadsMeasure(), v.posted, state.span).map(([o, c]) => `${o} ${count(c)}`).join(', ');
  return `<td class="right num" ${from ? `data-tip="${esc(from)}"` : ''}><b>${count(n.count)}</b>${n.count != null && n.days < state.span ? ` <span class="mut">(${n.days} of ${state.span} days)</span>` : ''}</td>`;
}

export function list() {
  const { data } = state, posted = data.videos.filter(v => v.posted), drafts = data.videos.filter(v => !v.posted).reverse();
  const platforms = data.results ? ['All', ...new Set(data.videos.flatMap(v => v.platforms.map(p => p.platform)))] : [];
  if (!data.results && NEED_RESULTS.includes(state.sort)) state.sort = 'posted';
  const m = leadsMeasure(), showLeads = m && posted.length && state.platform === 'All';
  if (!showLeads && state.sort === 'leads') state.sort = 'posted';
  const rows = posted.map(v => ({ v, n: numbers(v) })).filter(r => r.n);
  const by = { posted: r => r.v.posted, leads: r => leads(r.v)?.count, hook: r => r.v.score?.hook, story: r => r.v.score?.story, ladder: r => LEVELS.indexOf(r.v.score?.level),
    views: r => r.n.views, usual: r => r.n.usual, stayed: r => r.n.stayed }[state.sort];
  rows.sort((a, b) => { const x = by(a) ?? -1, y = by(b) ?? -1; return x < y ? 1 : x > y ? -1 : 0; });
  const all = rows.map(r => r.n), stayed = n => state.platform === 'All' ? times(n.stayed) : percent(n.stayed);
  main.innerHTML = `<div class="row"><h1>Videos</h1></div>
    <div class="totals">${showLeads ? `<div><b>${count(sinceDay(m.days, posted.map(v => v.posted).sort()[0]))}</b>leads since your first video</div>` : ''}${data.results ? `<div><b>${count(total(all, 'views'))}</b>views</div><div><b>${count(total(all, 'likes'))}</b>likes</div>` : ''}
      <div><b>${rows.length}</b>published</div><div><b>${drafts.length}</b>in progress</div></div>
    ${posted.length ? `<div class="row" style="margin-bottom:12px">${platforms.map(p =>
      `<button class="tab" data-platform="${esc(p)}" aria-current="${p === state.platform}">${p === 'All' ? 'All platforms' : esc(p)}</button>`).join('')}
      <label class="push mut">Sort by <select id="sort">${Object.entries(SORTS).filter(([k]) => k === 'leads' ? showLeads : data.results || !NEED_RESULTS.includes(k)).map(([k, t]) =>
        `<option value="${k}" ${k === state.sort ? 'selected' : ''}>${t}</option>`).join('')}</select></label></div>
    <div class="box scroll" style="padding:4px 6px"><table><thead><tr><th>Video</th><th>Posted</th>${showLeads ? '<th class="right">Leads</th>' : ''}<th>Hook</th><th>Story</th><th>Story ladder</th>
      ${data.results ? '<th class="right">Stayed past 3s</th><th class="right">Views</th><th class="right">Against your usual</th>' : ''}</tr></thead><tbody>
      ${rows.map(({ v, n }) => `<tr class="go" data-to="${esc(link(v.name))}"><td><div class="title">${v.poster ? `<img class="poster" src="${esc(v.poster)}" alt="">` : '<span class="poster"></span>'}
        <a href="${esc(link(v.name))}">${esc(v.name)}</a></div></td><td class="num">${day(v.posted)}</td>${showLeads ? leadsCell(v) : ''}${scoreCells(v.score)}
        ${data.results ? `<td class="right num">${stayed(n)}</td><td class="right num">${count(n.views)}</td><td class="right num">${times(n.usual)}</td>` : ''}</tr>`).join('')}
    </tbody></table></div>
    ${showLeads ? `<p class="mut">Leads are ${esc(m.name.toLowerCase())} in the ${state.span === 1 ? 'day' : `${state.span} days`} from posting. Videos posted close together count the same ones, so the column can add up to more than the total.</p>` : ''}
    <p class="mut">Filled squares are rungs of the story ladder it reached. An outlined square is strong enough but waits on a rung below it.
      ${data.results ? '1.0x is your middle video on the same platform. With all platforms shown, the multiples are averaged across them.' : ''}</p>` : ''}
    <div class="row" style="margin:24px 0 10px"><h2 style="margin:0">In progress</h2><button class="btn main plus push" id="new" aria-label="New video" title="New video">+</button></div>
    ${drafts.length ? `<div class="box scroll" style="padding:4px 6px"><table><tbody>${drafts.map(v => `<tr class="go" data-to="${esc(link(v.name))}"><td><div class="title">
      ${v.poster ? `<img class="poster" src="${esc(v.poster)}" alt="">` : ''}<a href="${esc(link(v.name))}">${esc(v.name)}</a></div></td>
      <td class="mut">Started ${day(v.started)}</td><td class="mut">${v.versions.length ? 'Cut, not published' : [v.script && `Script, ${count(v.script)} words`, v.footage && `${v.footage} ${v.footage === 1 ? 'recording' : 'recordings'}`].filter(Boolean).join(', ') || 'Empty'}</td>${scoreCells(v.score)}</tr>`).join('')}</tbody></table></div>`
      : '<p class="mut">Nothing yet. Press + to start a video.</p>'}`;
  $$('[data-platform]').forEach(b => { b.onclick = () => { state.platform = b.dataset.platform; list(); }; });
  if ($('#sort')) $('#sort').onchange = e => { state.sort = e.target.value; list(); };
  $$('tr.go').forEach(r => { r.onclick = () => { location.hash = r.dataset.to; }; });
  $('#new').onclick = create;
  tips();
}

function create() {
  const box = dialog(`<h2>New video</h2><form class="fields"><label>What is it about?<input name="topic" required maxlength="80"></label>
    <p class="mut">This makes its folder and opens the script. You can drop footage on it at any time.</p><p class="bad" role="alert"></p>
    <div class="row"><button class="btn" type="button" id="cancel">Cancel</button><button class="btn main push">Create</button></div></form>`);
  $('#cancel', box).onclick = () => box.close();
  $('form', box).onsubmit = e => {
    e.preventDefault();
    const topic = e.target.topic.value.trim();
    attempt($('.bad', box), async () => {
      const { name } = await post('new', { topic });
      box.close();
      location.hash = link(name, 'script');
    });
  };
}

function ladderBox(s) {
  const next = s.ladder.find(r => r.state === 'next'), reached = s.ladder.filter(r => r.state === 'reached').length;
  const says = { reached: () => 'Reached', next: r => `<b>Next: needs ${r.need}</b>`, waits: () => `Waits on ${next.rung.toLowerCase()}`, short: r => `Needs ${r.need}` };
  return `<div class="box"><h2 style="font-size:18px">${esc(s.level)}, rung ${reached} of 5</h2>
    <p>${next ? `To reach ${next.who}, ${next.rung.toLowerCase()} must go from ${Math.round(next.points)} to ${next.need}.
      ${s.ladder.some(r => r.state === 'waits') ? 'Some higher rungs are already strong enough, but each one needs the rungs below it.' : ''}` : 'Every rung reached.'}</p>
    <ol class="ladder">${s.ladder.map((r, i) => `<li class="${r.state}"><b>${i + 1}</b><b>${r.who}</b><span><b>${r.rung}.</b> ${ABOUT[r.rung]}</span>
      <span class="bar"><i style="width:${r.points * 5}%"></i><u style="left:${r.need * 5}%"></u></span><span class="num right">${Math.round(r.points)}/20</span><span>${says[r.state](r)}</span></li>`).reverse().join('')}</ol>${clarity(s.parts, 'story')}</div>`;
}

export function score(root, v, feedback) {
  const s = v.score, { judge } = state.data;
  const ask = judge ? `<button class="btn" id="score">${s ? 'Score it again' : 'Score it'}</button> <span class="mut">Uses ${esc(judge)} on this computer. It can take several minutes.</span><p class="bad" role="alert"></p>`
    : `<p class="mut">To score it, tell Claude: <code>Score "${esc(v.name)}"</code></p>`;
  root.innerHTML = s ? `${ladderBox(s)}
    <p class="mut">Story ${s.story}/100 is the five rungs added up, for the ${s.of === 'script' ? 'script' : 'finished cut'}. Marked by ${esc(s.judge)}. This is feedback on the writing, not a forecast of views.</p>
    <div class="two"><div>
      ${s.hook == null ? '' : `<div class="box"><h2>Hook ${s.hook}/100</h2>${Object.entries(ASKS).map(([k, t]) =>
        `<div class="part"><span>${t}</span>${bar(s.parts[`hook: ${k}`] || 0, 25)}<span class="num right">${Math.round(s.parts[`hook: ${k}`] || 0)}/25</span></div>`).join('')}${clarity(s.parts)}</div>`}
      <div class="box"><h2>Pace</h2><table>${Object.entries(s.measured).map(([k, x]) => `<tr><td>${esc(capital(k))}</td><td class="right num">${x}</td></tr>`).join('')}</table></div>
      <div class="box">${ask}</div></div>
    <div><div class="box"><h2>What would raise it</h2><ol>${feedback.steps.map(t => `<li>${esc(t)}</li>`).join('') || '<li>Nothing left to add.</li>'}</ol></div>
      <div class="box"><h2>Lines behind the score</h2>${quotes(feedback.quotes)}</div></div></div>`
    : `<div class="box"><h2>Not scored yet</h2><p>A score says where the script lands on the story ladder and what would raise it.</p>${ask}</div>`;
  if ($('#score')) $('#score').onclick = () => attempt($('.bad'), () => start('score', { video: v.name }, () => dispatchEvent(new Event('hashchange'))));
}

const quotes = marks => Object.entries(marks).filter(([, list]) => list.length).map(([kind, list]) => `<h2>${esc(capital(kind))}</h2>${list.slice(0, 3).map(m =>
  `<blockquote>“${esc(m.quote)}”${m.to ? ` then “${esc(m.to)}”` : ''}<small>${['', 'Weak', 'Solid', 'Strong'][m.strength]}. ${esc(m.why)}</small></blockquote>`).join('')}`).join('') || '<p class="mut">No lines marked.</p>';

export function results(root, v) {
  const rows = v.platforms.slice().sort((a, b) => b.views - a.views), most = Math.max(1, ...rows.map(r => r.views)), kinds = ['likes', 'comments', 'shares', 'saves'];
  const all = { platform: '<b>Total</b>', views: total(rows, 'views'), ...Object.fromEntries(kinds.map(k => [k, total(rows, k)])) };
  const cells = r => `<td class="right num">${count(r.views)}</td><td>${r === all ? '' : bar(r.views, most)}</td>${kinds.map(k => `<td class="right num">${count(r[k])}</td>`).join('')}<td class="right num">${percent(r.past3s)}</td>`;
  root.innerHTML = `${rows.length ? `<div class="box scroll"><h2>By platform</h2><table><thead><tr><th>Platform</th><th class="right">Views</th><th></th>${kinds.map(k =>
      `<th class="right">${capital(k)}</th>`).join('')}<th class="right">Stayed past 3s</th></tr></thead><tbody>
      ${rows.map(r => `<tr><td>${esc(r.platform)}</td>${cells(r)}</tr>`).join('')}<tr><td>${all.platform}</td>${cells(all)}</tr></tbody></table></div>` : '<div class="box"><p>No numbers for this video yet.</p></div>'}
    ${rows.some(r => r.curve.length > 1) ? `<div class="box"><h2>How many kept watching</h2><p class="mut">Percent of viewers over the length of the video. A platform that counts replays can pass 100.</p>
      <div class="charts">${rows.filter(r => r.curve.length > 1).map(retention).join('')}</div></div>` : ''}
    ${v.posted ? `<div class="box"><h2>Is it working?</h2>${state.data.measures.map(m => { const n = after(m, v.posted, state.span);
      return `<p><b>${esc(m.name)}:</b> ${n.count == null ? 'no numbers for those days' : `${count(n.count)} in ${n.days} ${n.days === 1 ? 'day' : 'days'} from posting`}</p>`; }).join('') || '<p>No measures yet.</p>'}
      <a href="#working">See all measures</a></div>` : ''}`;
  tips();
}

function retention(row) {
  const W = 240, H = 110, end = row.curve.at(-1)[0] || 1, top = Math.max(100, ...row.curve.map(p => p[1]));
  const x = s => 28 + (W - 36) * s / end, y = p => 8 + (H - 26) * (1 - p / top);
  return `<div><b>${esc(row.platform)}</b> <span class="mut">${row.past3s ? `${percent(row.past3s)} past 3s` : 'no 3s point'}</span>
    <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(row.platform)} retention">${[0, 50, 100].map(p =>
      `<line x1="28" x2="${W - 8}" y1="${y(p)}" y2="${y(p)}" stroke="var(--line)"/><text x="0" y="${y(p) + 4}">${p}</text>`).join('')}
    <polyline fill="none" stroke="var(--accent)" stroke-width="2" points="${row.curve.map(p => `${x(p[0])},${y(p[1])}`).join(' ')}"/>
    ${row.curve.map(p => `<circle cx="${x(p[0])}" cy="${y(p[1])}" r="4" fill="var(--accent)" stroke="var(--card)" stroke-width="2"/><circle cx="${x(p[0])}" cy="${y(p[1])}" r="12" fill="transparent" data-tip="${clock(p[0])}: ${Math.round(p[1])}%"/>`).join('')}
    <text x="28" y="${H}">0:00</text><text x="${W - 8}" y="${H}" text-anchor="end">${clock(end)}</text></svg></div>`;
}

export function tracks() {
  const { data } = state, n = data.videos.filter(v => v.platforms.length && v.score).length, outcomes = ['stayed past 3s', 'then to halfway', 'views'];
  const cell = m => {
    if (!m) return '<td>–</td><td class="mut">–</td>';
    const width = Math.abs(m[0]) * 50;
    return `<td><svg viewBox="0 0 120 14" style="width:110px" role="img" aria-label="${m[0]}"><line x1="60" x2="60" y1="0" y2="14" stroke="var(--mut)"/>
      <rect x="${m[0] < 0 ? 60 - width : 60}" y="3" width="${width}" height="8" rx="3" fill="var(--accent)" data-tip="${m[0] > 0 ? '+' : ''}${m[0]} over ${m[2]} videos"/></svg></td><td class="num mut">${Math.round(m[1] * 100)}% luck</td>`;
  };
  main.innerHTML = `<h1>What works</h1><p style="margin:8px 0 16px">${n < 20 ? `Not enough videos to trust yet: you have ${n}, and about 20 are needed for an ordinary link to show. ` : ''}Bars to the right mean a higher score went with a better result.</p>
    <div class="box scroll"><table><thead><tr><th>Signal</th>${outcomes.map(o => `<th colspan="2">${capital(o)}</th>`).join('')}</tr></thead>
    <tbody>${data.signals.map(s => `<tr><td>${esc(capital(s.name))}</td>${outcomes.map(o => cell(s[o])).join('')}</tr>`).join('')}</tbody></table></div>
    <p class="mut">“Luck” is the chance of a link at least this strong when there is none. With this many signals, a few under 5% are expected.</p>`;
  tips();
}
