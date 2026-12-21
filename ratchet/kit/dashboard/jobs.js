// The one long command that may be running (render, score, refresh), shown in the header.
import { box, dialog, esc, get, post } from './lib.js';

const label = document.getElementById('job');
let after = null;

/** Start a job; `done` runs when it finishes well. Throws if another one is still busy. */
export async function start(path, data, done) {
  after = done;
  show(await post(path, data));
}

export async function check() { show(await get('job')); }

function show(job) {
  if (!job.label) return;
  if (job.running) {
    label.textContent = `${job.label}, ${job.seconds}s`;
    setTimeout(() => check().catch(() => { label.textContent = 'The server has stopped.'; }), 1500);
    return;
  }
  const done = after;
  after = null;
  if (job.ok) {
    label.textContent = done ? `${job.label}: done` : '';
    if (done) done();
  } else if (done) {
    label.textContent = `${job.label}: failed`;
    if (box.open) box.close();
    dialog(`<h2>${esc(job.label)} didn't finish</h2><pre>${esc(job.tail.trim().split('\n').slice(-12).join('\n'))}</pre>
      <p>Not sure what this means? Copy it to Claude.</p><form method="dialog"><button class="btn main">Close</button></form>`);
  }
}
