"""EDL -> storyboard.html: one numbered card per clip (range) so feedback can be "clip 7 is too short".

Each card: start/mid/end frames, output time, source in/out, length, speed, what's said, and a warning
when an edge lands on speech (= the cut clips a word). Click a card to jump the render player there.
Each card has a notes box; "Copy notes" puts all notes on the clipboard as text to paste back to Claude.
Notes live in the browser (localStorage) keyed by source@start, so they survive re-renders.
With --serve the page is served from the edit dir on localhost and every note change is also written to
<storyboard>_notes.md next to it, so Claude reads the notes straight from disk (no copy/paste).

Usage: python -m ratchet.storyboard <edl.json> [--video final.mp4] [-o storyboard.html] [--serve [--port 8765]]
"""
from __future__ import annotations

import argparse
import html
import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

from .envelope import envelope, is_speech, speech_threshold
from .media import resolve_path
from .timeline import edl_rate, out_len
from .zoom import ZOOM_DEFAULTS

THUMB_W = 200


def clip_rows(edl: dict, edit_dir: Path, rate: str, edge_check=None) -> list[dict]:
    """One row per EDL range with output timing, words and edge warnings. edge_check(src, t) -> loud?"""
    rows, t_out = [], 0.0
    words_cache: dict[str, list] = {}
    rs = edl["ranges"]
    for i, r in enumerate(rs):
        src, a, b = r["source"], float(r["start"]), float(r["end"])
        if src not in words_cache:
            tp = edit_dir / "transcripts" / f"{src}.json"
            words_cache[src] = json.loads(tp.read_text()).get("words", []) if tp.exists() else []
        said = " ".join(w["text"].strip() for w in words_cache[src]
                        if w.get("type") == "word" and a <= w["start"] < b)
        # an edge is only a real cut if the neighbouring clip doesn't continue the same source there
        prev_cont = i > 0 and rs[i - 1]["source"] == src and abs(float(rs[i - 1]["end"]) - a) < 0.005
        next_cont = i + 1 < len(rs) and rs[i + 1]["source"] == src and abs(float(rs[i + 1]["start"]) - b) < 0.005
        warn = []
        if edge_check and not prev_cont and edge_check(src, a):
            warn.append("start cuts into sound")
        if edge_check and not next_cont and edge_check(src, b):
            warn.append("end cuts off sound")
        d = out_len(r, rate)
        rows.append({"n": i + 1, "src": src, "a": a, "b": b, "speed": float(r.get("speed", 1.0)),
                     "zoom": r.get("zoom"), "beat": r.get("beat", ""), "out": t_out, "len": d, "said": said, "warn": warn,
                     "key": f"{src}@{a:.2f}"})
        t_out += d
    return rows


def thumb(video: Path, t: float, dest: Path) -> None:
    if not dest.exists():
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(t, 0):.3f}", "-i", str(video), "-frames:v", "1",
                        "-vf", f"scale={THUMB_W}:-2", "-q:v", "5", str(dest)], check=True)


def page(rows: list[dict], title: str, video_rel: str | None, total: float) -> str:
    bar = "".join(f'<div class="seg {html.escape(r["beat"])}{" warn" if r["warn"] else ""}" data-n="{r["n"]}" '
                  f'style="flex:{r["len"]:.3f}" title="clip {r["n"]} · {r["len"]:.1f}s"></div>' for r in rows)
    cards = []
    for r in rows:
        imgs = "".join(f'<span class="tw"><img src="{html.escape(p)}" loading="lazy"><i class="grid"></i></span>' for p in r["thumbs"])
        speed = f' · <b>{r["speed"]:g}x</b>' if r["speed"] != 1 else ""
        z = r.get("zoom")
        if z:
            at = f' @ src {float(z["at"]):.2f}s' if "at" in z else ""
            kind = z.get("type", "punch")
            speed += f' · <span class="zoom">🔍 {html.escape(kind)} {"" if "to" in z else "~"}{float(z.get("to", ZOOM_DEFAULTS[kind])):g}x{at}</span>'
        warn = "".join(f'<div class="w">⚠ {w}</div>' for w in r["warn"])
        cards.append(f"""<div class="card" id="c{r['n']}" data-out="{r['out']:.3f}" data-len="{r['len']:.3f}" data-key="{html.escape(r['key'])}"
 data-label="clip {r['n']} (out {r['out']:.1f}-{r['out'] + r['len']:.1f}s, src {r['a']:.2f}-{r['b']:.2f})">
<div class="prog"><i></i></div><div class="hd"><span class="n">{r['n']}</span> {r['out']:.1f}s → {r['out'] + r['len']:.1f}s · <b>{r['len']:.1f}s</b>{speed}
 <span class="beat">{html.escape(r['beat'])}</span></div>
<div class="th">{imgs}</div>
<div class="meta">src {html.escape(r['src'])} {r['a']:.2f}–{r['b']:.2f}</div>{warn}
<div class="said">{html.escape(r['said']) or '<i>no speech</i>'}</div>
<textarea placeholder="note for clip {r['n']}… (too short, cuts my sound, head smaller…)"></textarea></div>""")
    player = (f'<div class="pw"><video id="v" src="{html.escape(video_rel)}" controls></video><div class="grid"></div></div>' if video_rel
              else '<p class="muted">no render found — pass --video</p>')
    return f"""<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Storyboard</title><style>
:root{{--bg:#fafafa;--fg:#1a1a1a;--card:#fff;--line:#ddd;--muted:#777;--acc:#1f7ae0;--warn:#d9480f;--nav:#9aa5b1;--speech:#1f7ae0}}
@media (prefers-color-scheme:dark){{:root{{--bg:#141414;--fg:#eee;--card:#1e1e1e;--line:#333;--muted:#999;--acc:#5aa2ff;--speech:#3d7fd6;--nav:#5c6670}}}}
body{{margin:0;background:var(--bg);color:var(--fg);font:14px/1.4 -apple-system,system-ui,sans-serif}}
header{{position:sticky;top:0;z-index:2;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 16px}}
h1{{font-size:16px;margin:0 0 6px}} .muted{{color:var(--muted)}}
.top{{display:flex;gap:16px;align-items:flex-start}} video{{display:block;max-height:52vh;max-width:45vw;background:#000}}
.pw{{position:relative;flex:none}} .grid{{position:absolute;inset:0;pointer-events:none;display:none;
--g:rgba(255,255,255,.4);--e:rgba(0,0,0,.18);
background:linear-gradient(90deg,transparent calc(33.33% - 1px),var(--e) 0,var(--g) calc(33.33%),var(--e) calc(33.33% + 1px),transparent 0 calc(66.67% - 1px),var(--e) 0,var(--g) calc(66.67%),var(--e) calc(66.67% + 1px),transparent 0),
linear-gradient(transparent calc(33.33% - 1px),var(--e) 0,var(--g) calc(33.33%),var(--e) calc(33.33% + 1px),transparent 0 calc(66.67% - 1px),var(--e) 0,var(--g) calc(66.67%),var(--e) calc(66.67% + 1px),transparent 0)}}
body.thirds .grid{{display:block}} .tw{{position:relative;width:33%;min-width:0;display:block}} .tw img{{width:100%;display:block}}
.bar{{position:relative;display:flex;height:28px;gap:1px;margin:8px 0;cursor:pointer;user-select:none;touch-action:none}}
.seg{{background:var(--speech);min-width:2px;opacity:.45}} .seg.on{{opacity:1;box-shadow:inset 0 -5px 0 var(--fg)}}
.ph{{position:absolute;top:-4px;bottom:-4px;width:2px;background:var(--fg);left:0;pointer-events:none}}
.tc{{font-variant-numeric:tabular-nums;margin-left:8px}}
.prog{{height:4px;background:var(--line);border-radius:2px;margin:-4px 0 6px;overflow:hidden}} .prog i{{display:block;height:100%;width:0;background:var(--acc)}}
.seg.nav{{background:var(--nav)}} .seg.warn{{outline:2px solid var(--warn);outline-offset:-2px}} .seg:hover{{opacity:.6}}
button{{font:inherit;padding:5px 10px;border:1px solid var(--line);background:var(--card);color:var(--fg);border-radius:6px;cursor:pointer}}
main{{display:grid;grid-template-columns:repeat(auto-fill,minmax(330px,1fr));gap:12px;padding:16px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:10px;cursor:pointer}}
.card.on{{outline:2px solid var(--acc)}} .card.has textarea{{border-color:var(--acc)}}
.n{{display:inline-block;min-width:26px;text-align:center;background:var(--fg);color:var(--bg);border-radius:5px;font-weight:700}}
.beat{{float:right;color:var(--muted)}} .th{{display:flex;gap:3px;margin:8px 0;overflow:hidden}} .th .tw{{border-radius:3px;overflow:hidden}}
.meta{{color:var(--muted);font-size:12px}} .zoom{{color:var(--acc);font-weight:600}} .w{{color:var(--warn);font-weight:600;font-size:12px}}
.said{{margin:6px 0;max-height:5.6em;overflow:auto}} textarea{{width:100%;box-sizing:border-box;min-height:44px;font:inherit;
background:var(--bg);color:var(--fg);border:1px solid var(--line);border-radius:6px;padding:5px}}
@media (max-width:700px){{.top{{flex-direction:column}} video{{max-width:100%}} main{{grid-template-columns:1fr}}}}
</style></head><body class="thirds">
<header><h1>{html.escape(title)} <span class="muted">· {len(rows)} clips · {total:.1f}s</span></h1>
<div class="top">{player}<div style="flex:1"><div class="bar" id="bar">{bar}<div class="ph" id="ph"></div></div>
<label title="helper only, not in the video"><input type="checkbox" id="thirds" checked> Thirds grid</label> <button id="copy">Copy notes</button> <button id="clear">Clear notes</button> <span class="tc" id="tc"></span> <span id="msg" class="muted"></span>
<p class="muted">Blue = speech, grey = sped-up navigation, red outline = a cut lands on sound. Click a card to play it.</p></div></div></header>
<main>{''.join(cards)}</main>
<script>
const NS = {json.dumps("sb:" + title)}, v = document.getElementById('v');
const load = () => {{ try {{ return JSON.parse(localStorage.getItem(NS) || '{{}}') }} catch (e) {{ return {{}} }} }};
const save = o => {{ try {{ localStorage.setItem(NS, JSON.stringify(o)) }} catch (e) {{}} }};
const notes = load();
document.querySelectorAll('.card').forEach(c => {{
  const ta = c.querySelector('textarea'), k = c.dataset.key;
  ta.value = notes[k] || ''; c.classList.toggle('has', !!ta.value);
  ta.addEventListener('click', e => e.stopPropagation());
  ta.addEventListener('input', () => {{ const o = load(); if (ta.value) o[k] = ta.value; else delete o[k]; save(o); c.classList.toggle('has', !!ta.value); push() }});
  c.addEventListener('click', () => {{ if (!v) return; v.currentTime = +c.dataset.out + 0.001; v.play() }});
}});
// --serve: write the notes to disk next to the page (Claude reads them); debounced, silent when opened as a file
const notesText = () => {{ const l = [...document.querySelectorAll('.card')].filter(c => c.querySelector('textarea').value.trim())
  .map(c => `- ${{c.dataset.label}}: ${{c.querySelector('textarea').value.trim()}}`); return `Storyboard notes for ${{NS.slice(3)}}:\\n` + l.join('\\n') + '\\n' }};
let pt; const push = () => {{ if (location.protocol === 'file:') return; clearTimeout(pt);
  pt = setTimeout(() => fetch('notes?page=' + encodeURIComponent(location.pathname.split('/').pop()), {{method: 'POST', body: notesText()}})
    .then(r => msg(r.ok ? 'notes saved for Claude' : 'notes NOT saved')).catch(() => msg('notes NOT saved (server down?)')), 600) }};
push();
const th = document.getElementById('thirds');
try {{ if (localStorage.getItem('sb:thirds') === '0') {{ th.checked = false; document.body.classList.remove('thirds') }} }} catch (e) {{}}
th.onchange = () => {{ document.body.classList.toggle('thirds', th.checked); try {{ localStorage.setItem('sb:thirds', th.checked ? '1' : '0') }} catch (e) {{}} }};
// playback follow: highlight the playing clip, fill its progress, move the playhead
const cards = [...document.querySelectorAll('.card')], segs = [...document.querySelectorAll('.seg')];
const TOTAL = {total:.3f}, bar = document.getElementById('bar'), ph = document.getElementById('ph'), tc = document.getElementById('tc');
const fmt = t => `${{Math.floor(t / 60)}}:${{(t % 60).toFixed(1).padStart(4, '0')}}`;
let cur = -1;
function follow() {{
  const t = v ? v.currentTime : 0;
  let i = cards.findIndex((c, k) => t < +c.dataset.out + +c.dataset.len || k === cards.length - 1);
  if (i !== cur) {{
    if (cur >= 0) {{ cards[cur].classList.remove('on'); segs[cur].classList.remove('on'); cards[cur].querySelector('.prog i').style.width = 0 }}
    cards[i].classList.add('on'); segs[i].classList.add('on'); cur = i;
    if (!(document.activeElement && document.activeElement.tagName === 'TEXTAREA')) cards[i].scrollIntoView({{block: 'nearest', behavior: 'smooth'}});
  }}
  const c = cards[i];
  c.querySelector('.prog i').style.width = Math.min(100, (t - c.dataset.out) / c.dataset.len * 100) + '%';
  ph.style.left = Math.min(100, t / TOTAL * 100) + '%';
  tc.textContent = `clip ${{i + 1}} · ${{fmt(t)}} / ${{fmt(TOTAL)}}`;
}}
if (v) {{
  (function loop() {{ follow(); requestAnimationFrame(loop) }})();
  const seek = e => {{ const r = bar.getBoundingClientRect(); v.currentTime = Math.max(0, Math.min(1, (e.clientX - r.left) / r.width)) * TOTAL }};
  bar.addEventListener('pointerdown', e => {{ bar.setPointerCapture(e.pointerId); seek(e); bar.onpointermove = seek }});
  bar.addEventListener('pointerup', () => bar.onpointermove = null);
}} else segs.forEach(s => s.onclick = () => document.getElementById('c' + s.dataset.n).scrollIntoView({{block: 'center'}}));
const msg = t => {{ document.getElementById('msg').textContent = t; setTimeout(() => document.getElementById('msg').textContent = '', 2500) }};
document.getElementById('copy').onclick = async () => {{
  const lines = [...document.querySelectorAll('.card')].filter(c => c.querySelector('textarea').value.trim())
    .map(c => `- ${{c.dataset.label}}: ${{c.querySelector('textarea').value.trim()}}`);
  if (!lines.length) return msg('no notes yet');
  const txt = `Storyboard notes for ${{NS.slice(3)}}:\\n` + lines.join('\\n');
  try {{ await navigator.clipboard.writeText(txt); msg(`copied ${{lines.length}} note(s) — paste them to Claude`) }}
  catch (e) {{ prompt('Copy these notes:', txt) }}
}};
document.getElementById('clear').onclick = () => {{ save({{}}); document.querySelectorAll('textarea').forEach(t => t.value = '');
  document.querySelectorAll('.card').forEach(c => c.classList.remove('has')); msg('cleared'); push() }};
</script></body></html>"""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("edl", type=Path)
    ap.add_argument("--video", type=Path, help="render to play (default: final.mp4 next to the EDL, if any)")
    ap.add_argument("-o", "--output", type=Path)
    ap.add_argument("--serve", action="store_true", help="serve on localhost; notes are written to <storyboard>_notes.md")
    ap.add_argument("--port", type=int, default=8765)
    a = ap.parse_args()
    out = write(a.edl, a.video, a.output)
    if a.serve:
        serve(out.parent, a.port, out.name)


def write(edl_path: Path, video: Path | None = None, output: Path | None = None) -> Path:
    """storyboard_<edl>.html next to the EDL: numbered clip cards with frames of the render, cut-into-sound flags."""
    edl_path = Path(edl_path).resolve()
    edit_dir = edl_path.parent
    edl = json.loads(edl_path.read_text())
    rate = edl_rate(edl, edit_dir)
    srcs = {k: resolve_path(v, edit_dir) for k, v in edl["sources"].items()}

    env: dict[str, tuple] = {}

    def loud(src: str, t: float) -> bool:
        if src not in env:
            db = envelope(srcs[src], edit_dir / "ae")
            env[src] = (db, speech_threshold(db))
        db, thr = env[src]
        return is_speech(db, t, thr)

    rows = clip_rows(edl, edit_dir, rate, loud)
    out = Path(output or edit_dir / f"storyboard_{edl_path.stem}.html").resolve()
    tdir = out.parent / "storyboard_thumbs"
    tdir.mkdir(exist_ok=True)
    video = Path(video or (edit_dir / "final.mp4")).resolve()
    stamp = int(video.stat().st_mtime) if video.exists() else 0
    for r in rows:
        r["thumbs"] = []
        if video.exists():  # frames of the render itself, so zooms/layout show on the cards
            ts_ = (r["out"] + 0.05, r["out"] + r["len"] / 2, r["out"] + r["len"] - 0.07)
            files = [(video, t, tdir / f"{video.stem}_{stamp}_{t:.2f}.jpg") for t in ts_]
        else:
            files = [(srcs[r["src"]], t, tdir / f"{r['src']}_{t:.2f}.jpg".replace(" ", "_"))
                     for t in (r["a"] + 0.05, (r["a"] + r["b"]) / 2, r["b"] - 0.05)]
        for src_v, t, p in files:
            thumb(src_v, t, p)
            r["thumbs"].append(p.relative_to(out.parent).as_posix())
    video_rel = f"{os.path.relpath(video, out.parent)}?v={stamp}" if video.exists() else None  # ?v: no stale cache
    total = sum(r["len"] for r in rows)
    out.write_text(page(rows, f"{edit_dir.parent.parent.name if edit_dir.parent.name == 'footage' else edit_dir.parent.name} / {edl_path.stem}", video_rel, total))
    nwarn = sum(bool(r["warn"]) for r in rows)
    _check_js(out)
    print(f"storyboard → {out} ({len(rows)} clips, {total:.1f}s, {nwarn} with cut-into-sound warnings)")
    return out


def serve(root: Path, port: int, page_name: str) -> None:
    """Static server for the edit dir + POST /notes -> <page>_notes.md."""
    import re

    from .web import FileHandler, listen

    class H(FileHandler):
        def __init__(self, *args, **kw):
            super().__init__(*args, directory=str(root), **kw)

        def do_POST(self):
            m = re.match(r"/notes\?page=([\w.\-]+\.html)$", self.path)
            if not m:
                return self.send_error(404)
            (root / (Path(m.group(1)).stem + "_notes.md")).write_text(self.body().decode("utf-8"))
            self.send_response(204)
            self.end_headers()

    print(f"serving {root} -> http://localhost:{port}/{page_name}  (notes -> {Path(page_name).stem}_notes.md)")
    listen(H, port).serve_forever()


def _check_js(page_path: Path) -> None:
    """A JS syntax error silently kills notes/copy/playback, so syntax-check the page script with node (if installed)."""
    if not shutil.which("node"):
        return
    js = page_path.read_text().split("<script>")[1].split("</script>")[0]
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
        f.write(js)
    r = subprocess.run(["node", "--check", f.name], capture_output=True, text=True)
    Path(f.name).unlink()
    if r.returncode:
        raise SystemExit(f"storyboard page script is broken (notes would not work):\n{r.stderr}")


if __name__ == "__main__":
    main()
