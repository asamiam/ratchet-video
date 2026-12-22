"""ratchet dashboard: your videos, their scripts, scores and what they did, on one page. Click a video to work on it.

  ratchet dashboard [--port 8770] [--no-open]     serve it on this computer
  ratchet dashboard --refresh                     only fetch new numbers ([tetra] and [measures] commands), then stop

It shows what the workspace holds: scores from `ratchet score`, results.csv, measures (ratchet.measures). Page edits go to
edit/page_<ver>.json (ratchet.changes), never into video.py or your footage; Render runs `ratchet build` with them. The script
editor writes script.md (ratchet.script), and files you drop are copied in (ratchet.files).
In ratchet.toml: [score] judge = "<Ollama model>" adds a Score button; site = "https://..." fills in the link maker;
leads = "<measure>" shows that measure's count after each post as Leads in the list of videos.
"""
from __future__ import annotations

import argparse
import csv
import datetime
import hashlib
import json
import re
import subprocess
import sys
import threading
import time
import webbrowser
from dataclasses import asdict
from pathlib import Path
from urllib.parse import parse_qs, urlencode, urlsplit

from . import changes, files, library, measures, media, notes, project, results, score, script, tetra
from .library import Video, videos
from .paths import CACHE, CONFIG, KIT, WORKSPACE
from .web import FileHandler, listen

PAGE = KIT / "dashboard"
POLICY = "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'"
FRAMES = threading.Semaphore(4)     # ffmpeg at once


# -------- what the page shows ------------------------------------------------


def ladder(parts: dict[str, float], level: int) -> list[dict]:
    """The five rungs, lowest first. state: reached | next (the one to work on) | waits (strong enough, but a rung below
    it isn't) | short."""
    out = []
    for n, rung in enumerate(score.RUNGS):
        points, need = parts.get(f"story: {rung.lower()}", 0), score.REACHED[n]
        state = "reached" if n < level else "next" if n == level else "waits" if points >= need else "short"
        out.append({"who": score.LEVELS[n + 1], "rung": rung, "points": points, "need": need, "state": state})
    return out


def scored(last: dict | None) -> dict | None:
    if not last or not last.get("parts"):
        return None
    return {"hook": last.get("hook"), "story": last["score"], "level": score.LEVELS[last["level"]], "of": last.get("of", "script"),
            "judge": last["judge"], "parts": last["parts"], "measured": last.get("measured", {}), "ladder": ladder(last["parts"], last["level"])}


def main_version(v: Video, last: dict | None) -> str | None:
    """The version its score is about, else the everyday one."""
    of, have = (last or {}).get("of", "").removeprefix("cut "), v.versions()
    return of if of in have else have[0] if have else None


def stamp(path: Path) -> int:
    return int(path.stat().st_mtime)


def frame_url(v: Video, ver: str, t: float, source: str | None = None) -> str:
    at = {"source": source} if source else {}
    made = v.render(ver) if not source else None
    return "/frame?" + urlencode({"video": v.name, "ver": ver, "t": f"{t:.2f}", **at, "v": stamp(made) if made else 0})


def film_url(v: Video, ver: str) -> str | None:
    made = v.render(ver)
    return "/film?" + urlencode({"video": v.name, "ver": ver, "v": stamp(made)}) if made else None


def rows(root: Path) -> list[dict]:
    path = root / "results.csv"
    return list(csv.DictReader(path.read_text().splitlines())) if path.exists() else []


def platform_row(r: dict) -> dict:
    counts = {k: int(float(r[k])) if r.get(k) else None for k in ("views", "likes", "comments", "shares", "saves", "followers")}
    return {"platform": r["platform"], **counts, "past3s": results.hold(r), "curve": results.curve(r.get("curve") or "")}


def tracked(judged: dict[str, dict], outcomes: dict[str, dict[str, float]]) -> list[dict]:
    """Each score part against each result: [rank correlation, odds by luck, videos] or None."""
    out = []
    for name in dict.fromkeys(k for s in judged.values() for k in s):
        found = {}
        for what, result in outcomes.items():
            both = [v for v in judged if name in judged[v] and v in result]
            m = results.match([judged[v][name] for v in both], [result[v] for v in both])
            found[what] = m and [round(m[0], 2), round(m[1], 3), len(both)]
        out.append({"name": name, **found})
    return out


def overview(root: Path = WORKSPACE) -> dict:
    numbers = rows(root)
    outcomes = {name: results.against_platform(numbers, value) for name, value in results.OUTCOMES.items()}
    listed, judged = [], {}
    for v in videos(root).values():
        last = results.last_score(v.edit)
        if last:
            judged[v.name] = results.signals(last)
        ver = main_version(v, last)
        listed.append({"name": v.name, "started": v.started, "posted": v.posted, "ver": ver, "versions": v.versions(),
                       "script": len(script.spoken(script.load(v.folder)).split()),
                       "footage": len(files.listing(v.folder)["footage"]), "score": scored(last),
                       "poster": frame_url(v, ver, 1) if ver and v.render(ver) else None,
                       "platforms": [platform_row(r) for r in numbers if r["video"] == v.name],
                       "usual": {k: o[v.name] for k, o in outcomes.items() if v.name in o}})
    return {"videos": listed, "signals": tracked(judged, outcomes), "measures": measures.read(root),
            "today": datetime.date.today().isoformat(), "results": bool(numbers), "tetra": tetra.connected(),
            "judge": CONFIG.get("score", {}).get("judge"), "site": CONFIG.get("site", ""),
            "leads": CONFIG.get("leads")}


def feedback(v: Video, last: dict | None) -> dict:
    """The quotes behind the score, and what would raise it."""
    of = (last or {}).get("of", "script")
    ver = of.removeprefix("cut ")
    path = v.edit / ("story.json" if of == "script" else f"story_{ver}.json")
    if not last or not path.exists():
        return {"quotes": {}, "steps": []}
    marks = json.loads(path.read_text())
    words = score.in_cut(v.edit, ver)[0] if of != "script" else score.paced(script.spoken(script.load(v.folder)))
    result = score.score(words, marks)
    return {"quotes": {k: marks.get(k, []) for k in (*score.KINDS, "lost")}, "steps": result.next_steps()[:4]}


def shown(line: dict, imgs: list[str], out: float | None) -> dict:
    ranges = line["ranges"]
    return {"name": line["name"], "words": line["words"], "len": round(line["len"], 2), "source": line["source"],
            "span": [ranges[0]["start"], ranges[-1]["end"]], "imgs": imgs, "out": out}


def with_frames(v: Video, ver: str, found: list[dict], finished: list[dict]) -> list[dict]:
    """Lines for the page, each with its start, middle and end: of the finished video when the line is in it, else of the footage."""
    def spots(a: float, b: float) -> tuple[float, float, float]:
        return min(a + 0.05, b), (a + b) / 2, max(b - 0.07, a)

    done = {line["name"]: line for line in finished} if v.render(ver) else {}
    out = []
    for line in found:
        if at := done.get(line["name"]):
            out.append(shown(line, [frame_url(v, ver, t) for t in spots(at["out"], at["out"] + at["len"])], round(at["out"], 2)))
        else:
            r = line["ranges"][0]
            out.append(shown(line, [frame_url(v, ver, t, line["source"]) for t in spots(r["start"], r["end"])], None))
    return out


def planned(v: Video, ver: str, edits: dict) -> dict:
    """The cut these edits would make, without writing anything."""
    from .spec import build, load
    return build(load(v.folder), ver, edits, library.edit_of)[0]


def in_script(v: Video, found: list[dict]) -> list[dict]:
    return script.along([" ".join(w[0] for w in line["words"]) for line in found], script.parse(script.load(v.folder)), script.visuals(v.edit))


def editor(v: Video, ver: str) -> dict:
    edl, edits = library.cut(v, ver), changes.load(v.edit, ver)
    finished = library.lines(edl, v.edit, v.editable)
    out = {"name": v.name, "ver": ver, "versions": v.versions(), "film": film_url(v, ver), "editable": v.editable,
           "changes": edits, "problem": None, "now": None, "lines": with_frames(v, ver, finished, finished),
           "feedback": feedback(v, results.last_score(v.edit)), "rendered": edl.get("page", {}) == {k: x for k, x in edits.items() if k != "notes"}}
    if v.editable:
        try:
            base = library.lines(planned(v, ver, {}), v.edit, True)
            only = {**edits, "order": list(edits.get("reused", {})), "removed": [line["name"] for line in base]}
            taken = library.lines(planned(v, ver, only), v.edit, True) if edits.get("reused") else []
            out["lines"] = with_frames(v, ver, base + taken, finished)
            out["now"] = lengths(v, ver, edits)
        except (ValueError, SystemExit) as e:
            out["problem"] = str(e)
    out["lines"] = [{**line, **at} for line, at in zip(out["lines"], in_script(v, out["lines"]), strict=True)]
    return out


def lengths(v: Video, ver: str, edits: dict) -> dict[str, float]:
    """line -> seconds in the cut these edits make, in order."""
    return {line["name"]: round(line["len"], 2) for line in library.lines(planned(v, ver, edits), v.edit, True)}


def cut_page(v: Video) -> dict | None:
    """The clips of the last cut, for the Script tab: which file each is from, and where it is in the script."""
    ver = main_version(v, results.last_score(v.edit))
    if not ver:
        return None
    edl, home = library.cut(v, ver), v.folder.resolve()
    found = library.lines(edl, v.edit, v.editable)
    come = {s: (v.edit / p).resolve() for s, p in edl["sources"].items()}
    return {"ver": ver, "lines": [{"name": line["name"], "quote": at["quote"], "visuals": [x["quote"] for x in at["visuals"]],
                                   "file": str(p.relative_to(home)) if (p := come[line["source"]]).is_relative_to(home) else None}
                                  for line, at in zip(found, in_script(v, found), strict=True)]}


def script_page(v: Video) -> dict:
    """The script, its last score with the lines behind it, the suggestions and the chat."""
    text, last, talk = script.load(v.folder), results.last_score(v.edit, script=True), script.chat(v.edit)
    marks = v.edit / "story.json"
    hooked = json.loads(marks.read_text()).get("hook", {}) if last and marks.exists() else {}
    fed = feedback(v, last)
    sent = talk[-1]["at"] if talk and talk[-1]["who"] == "me" else None
    return {"name": v.name, "parts": [asdict(p) for p in script.parse(text)], "base": script.version(v.folder), "before": script.before(v.folder),
            "kept": bool(script.versions(v.folder)),
            "score": scored(last), "stale": bool(last) and last["script"] != score.fingerprint(script.spoken(text)), "steps": fed["steps"],
            "flow": score.flow(script.spoken(text)),
            "marks": [{"kind": k, **m} for k, found in [*hooked.items(), *fed["quotes"].items()] for m in found],
            "suggestions": script.suggestions(v.edit), "visuals": script.visuals(v.edit), "chat": talk,
            "files": files.listing(v.folder), "cut": cut_page(v), "listening": notes.listening(CACHE),
            "waiting": bool(sent) and notes.waiting(said_key(v, sent), CACHE), "pace": score.WORDS_PER_S,
            "code": max(stamp(p) for p in PAGE.iterdir())}


def clips(root: Path = WORKSPACE) -> list[dict]:
    """Every line of every finished video, to search and use again."""
    out = []
    for v in videos(root).values():
        ver = main_version(v, results.last_score(v.edit))
        if not ver or not v.render(ver):
            continue
        for n, line in enumerate(library.lines(library.cut(v, ver), v.edit, v.editable)):
            if line["len"] >= 0.5:
                out.append({"video": v.name, "ver": ver, "n": n, "said": " ".join(w[0] for w in line["words"]), "len": round(line["len"], 1),
                            "out": round(line["out"], 2), "img": frame_url(v, ver, line["out"] + line["len"] / 2), "film": film_url(v, ver)})
    return out


# -------- what the page can do -----------------------------------------------


def asked(name, ver=None) -> Video:
    v = videos().get(name) if isinstance(name, str) else None
    if v is None:
        raise ValueError(f"no video called {name!r}")
    if ver is not None and ver not in v.versions():
        raise ValueError(f"{name} has no version {ver!r}")
    return v


def save_changes(v: Video, ver: str, sent: dict) -> dict:
    """Keep the page's edits. A reused line's footage comes from what use_clip saved, never from the page."""
    changes.check(sent)
    saved = changes.load(v.edit, ver).get("reused", {})
    named = {*sent.get("order", []), *sent.get("removed", [])}
    edits = {**sent, "reused": {k: x for k, x in saved.items() if k in named}}
    if changes.edits_cut(edits) and not v.editable:
        raise ValueError("this video has no edit/video.py, so only notes can be saved")
    now = lengths(v, ver, edits) if v.editable else None    # raises when the edits can't make a cut
    changes.save(v.edit, ver, edits)
    return {"changes": changes.load(v.edit, ver), "now": now}


def use_clip(v: Video, ver: str, other: Video, other_ver: str, n: int) -> dict:
    """Add line n of another video's cut to the end of this one."""
    if not v.editable:
        raise ValueError("this video has no edit/video.py, so clips can't be added to it")
    found = library.lines(library.cut(other, other_ver), other.edit, other.editable)
    if not isinstance(n, int) or not 0 <= n < len(found):
        raise ValueError("that clip is not there any more")
    edits = changes.load(v.edit, ver)
    reused = edits.setdefault("reused", {})
    name = next(f"reuse_{i}" for i in range(1, 1000) if f"reuse_{i}" not in reused)
    reused[name] = {"video": other.name, "ranges": [{k: r[k] for k in ("source", *changes.KEEP) if k in r} for r in found[n]["ranges"]]}
    order = edits.get("order") or [line["name"] for line in library.lines(planned(v, ver, {}), v.edit, True)]
    edits["order"] = [*order, name]
    planned(v, ver, edits)
    changes.save(v.edit, ver, edits)
    return {"added": name}


def send_notes(v: Video, ver: str) -> dict:
    """Tell whoever runs `ratchet notes --wait` that the notes are ready. listening: someone is."""
    edits, page = changes.load(v.edit, ver), editor(v, ver)
    if not edits:
        raise ValueError("there are no notes or edits to send yet")
    order = list(page["now"] or {}) or [line["name"] for line in page["lines"] if line["name"] not in edits.get("removed", [])]
    heard = notes.listening(CACHE)
    notes.send(f"{v.name} {ver}", notes.write_up(v.name, ver, changes.path(v.edit, ver), page["lines"], order, edits), CACHE)
    return {"listening": heard, "notes": len(edits.get("notes", {}))}


def said_key(v: Video, at: str) -> str:
    return f"{v.name} script {at}"


def save_script(v: Video, d: dict) -> dict:
    saved = script.save(v.folder, v.name, d.get("parts"), d.get("base"), d.get("replace") is True)
    script.change_visuals(v.edit, d.get("visuals", []))
    return {"saved": saved, "base": script.version(v.folder)}


def say(v: Video, text, about=None) -> dict:
    """A message about the script, an answer to one suggestion, or about words picked in it (about, with only a quote).
    What the script says now is kept first, so a rewrite can be undone."""
    if about is not None:
        if not isinstance(about, dict) or not all(isinstance(about.get(k), str | None) for k in ("quote", "say", "better")):
            raise ValueError("that is not a suggestion")
        about = {k: about.get(k) for k in ("quote", "say", "better")}
    at = script.say(v.edit, "me", text, about)
    which = ""
    if about and about["say"] is None:
        which = f"(about these words, which they selected: {json.dumps(about['quote'], ensure_ascii=False)})\n"
    elif about:
        which = f"(replying to this suggestion: {json.dumps(about, ensure_ascii=False)})\n"
    script.snapshot(v.folder)
    notes.send(said_key(v, at), f"Message about the script of {v.name} ({v.folder / 'script.md'}):\n{which}{text.strip()}", CACHE)
    return {}


class Job:
    """One long command at a time (a render, a score, a refresh), run as you would type it."""

    def __init__(self):
        self.lock, self.label, self.process, self.began = threading.Lock(), None, None, 0.0
        self.log = CACHE / "dashboard" / "job.log"

    def start(self, label: str, *args: str) -> dict:
        with self.lock:
            if self.process and self.process.poll() is None:
                raise ValueError(f"still busy: {self.label}")
            self.log.parent.mkdir(parents=True, exist_ok=True)
            with self.log.open("w") as f:
                self.process = subprocess.Popen([sys.executable, "-m", "ratchet.cli", *args], cwd=WORKSPACE, stdout=f, stderr=subprocess.STDOUT)
            self.label, self.began = label, time.monotonic()
        return self.status()

    def status(self) -> dict:
        if not self.process:
            return {"label": None}
        code = self.process.poll()
        return {"label": self.label, "running": code is None, "ok": code == 0, "seconds": round(time.monotonic() - self.began),
                "tail": self.log.read_text(errors="replace")[-1500:]}


JOB = Job()


def new_video(topic: str) -> dict:
    topic = topic.strip() if isinstance(topic, str) else ""
    if not re.fullmatch(r"\w[\w ,.'&()-]{0,79}", topic):
        raise ValueError("a name starts with a letter or number, with no slashes")
    if topic.lower() in {name.lower() for name in videos()}:
        raise ValueError(f"there is already a video called {topic}")
    project.create(topic, datetime.date.today().isoformat())
    return {"name": topic}


def score_video(v: Video, of_script: bool = False) -> dict:
    judge = CONFIG.get("score", {}).get("judge")
    if not judge:
        raise ValueError('no judge: add [score] judge = "<Ollama model>" to ratchet.toml, or ask Claude to score it')
    ver = None if of_script else main_version(v, results.last_score(v.edit))
    return JOB.start(f"Scoring {v.name}", "score", str(v.folder), "--judge", judge, *(["--cut", ver] if ver else []))


POSTS = {
    "/api/changes": lambda d: save_changes(asked(d.get("video"), d.get("ver")), d["ver"], d.get("changes")),
    "/api/reuse": lambda d: use_clip(asked(d.get("video"), d.get("ver")), d["ver"], asked(d.get("from"), d.get("from_ver")), d["from_ver"],
                                     d.get("n")),
    "/api/send": lambda d: send_notes(asked(d.get("video"), d.get("ver")), d["ver"]),
    "/api/render": lambda d: JOB.start(f"Rendering {d.get('video')}", "build", str(asked(d.get("video"), d.get("ver")).folder), "--ver", d["ver"]),
    "/api/score": lambda d: score_video(asked(d.get("video")), d.get("script") is True),
    "/api/script": lambda d: save_script(asked(d.get("video")), d),
    "/api/say": lambda d: say(asked(d.get("video")), d.get("text"), d.get("about")),
    "/api/dismiss": lambda d: script.dismiss(asked(d.get("video")).edit, d.get("suggestion")),
    "/api/clear": lambda d: script.clear(asked(d.get("video")).edit, d.get("mark")),
    "/api/new": lambda d: new_video(d.get("topic")),
    "/api/measure": lambda d: measures.add(str(d.get("name", "")), str(d.get("text", ""))),
    "/api/refresh": lambda d: JOB.start("Refreshing numbers", "dashboard", "--refresh"),
}
GETS = {
    "/api/overview": lambda q: overview(),
    "/api/video": lambda q: editor(asked(q.get("video"), q.get("ver", "")), q["ver"]),
    "/api/script": lambda q: script_page(asked(q.get("video"))),
    "/api/versions": lambda q: script.versions(asked(q.get("video")).folder),
    "/api/files": lambda q: files.listing(asked(q.get("video")).folder),
    "/api/clips": lambda q: clips(),
    "/api/job": lambda q: JOB.status(),
}


def refresh() -> list[str]:
    problems = []
    if CONFIG.get("tetra", {}).get("views"):
        try:
            print(tetra.pull())
        except (SystemExit, OSError, ValueError, KeyError) as e:
            problems.append(f"Tetra: {e}")
    return problems + measures.refresh()


# -------- the server ---------------------------------------------------------


def frame(v: Video, ver: str, t: float, source: str | None) -> Path:
    """A still of the finished video at t, or of one of its sources with that line's framing."""
    if source is None:
        film, look = v.render(ver), ""
    else:
        edl = library.cut(v, ver)
        if source not in edl["sources"]:        # added on the page since the last render
            edl = planned(v, ver, changes.load(v.edit, ver))
        film = (v.edit / edl["sources"][source]).resolve()
        look = next((r.get("vf") or "" for r in edl["ranges"] if r["source"] == source), "")
    if not film or not film.exists():
        raise ValueError("no film")
    return still(film, t, look)


def still(film: Path, t: float, look: str = "") -> Path:
    """A small picture of a file at t, kept in .ratchet/."""
    key = hashlib.sha1(f"{film}{stamp(film)}{t:.2f}{look}".encode()).hexdigest()[:16]
    out = CACHE / "dashboard" / f"{key}.jpg"
    if not out.exists():
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(f".{threading.get_ident()}.jpg")
        with FRAMES:
            framed = [f"{media.fit(film)},{look},scale=240:-2"] if look else []
            for vf in (*framed, "scale=240:-2"):        # its framing, or the plain picture if that doesn't fit
                ran = subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{max(t, 0):.2f}", "-i", str(film), "-frames:v", "1",
                                      "-vf", vf, "-q:v", "5", str(tmp)], capture_output=True)
                if ran.returncode == 0 and tmp.exists():
                    break
        if not tmp.exists():
            raise ValueError(f"no picture at {t:.2f}s")
        tmp.replace(out)
    return out


def thumb(path: Path) -> Path:
    """A picture of a file: a second in, or its first frame when it is shorter or is a picture."""
    try:
        return still(path, 1)
    except ValueError:
        return still(path, 0)


class Dashboard(FileHandler):
    def reply(self, data, code: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def end_headers(self):
        if urlsplit(getattr(self, "path", "")).path not in ("/film", "/frame", "/file", "/still"):     # those change address when they change
            self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Security-Policy", POLICY)
        self.send_header("X-Content-Type-Options", "nosniff")
        super().end_headers()

    def answer(self, make) -> None:
        try:
            self.reply(make())
        except (ValueError, TypeError, KeyError, SystemExit) as e:
            self.reply({"error": str(e)}, 400)

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path in GETS:
            return self.answer(lambda: GETS[url.path]({k: v[0] for k, v in parse_qs(url.query).items()}))
        super().do_GET()

    def do_POST(self):
        path = urlsplit(self.path).path
        if path == "/api/upload" and self.headers.get("Content-Type") == "application/octet-stream":     # never what a plain form can send
            return self.answer(self.upload)
        if path not in POSTS or self.headers.get("Content-Type") != "application/json":
            return self.send_error(404)
        self.answer(lambda: POSTS[path](dict(json.loads(self.body() or b"{}"))) or {})

    def upload(self) -> dict:
        q = {k: v[0] for k, v in parse_qs(urlsplit(self.path).query).items()}
        return files.receive(asked(q.get("video")).folder, q.get("kind", ""), q.get("name", ""), int(self.headers.get("Content-Length") or 0),
                             self.rfile, float(q.get("modified", 0)) / 1000)

    def translate_path(self, path: str) -> str:
        """Only the page's own files, frames and finished videos: never a path the browser made up."""
        url, missing = urlsplit(path), str(PAGE / "nothing here")
        q = {k: v[0] for k, v in parse_qs(url.query).items()}
        try:
            if url.path == "/film":
                return str(asked(q.get("video"), q.get("ver", "")).render(q["ver"]) or missing)
            if url.path == "/frame":
                return str(frame(asked(q.get("video"), q.get("ver", "")), q["ver"], float(q.get("t", 0)), q.get("source")))
            if url.path in ("/file", "/still"):
                path = files.find(asked(q.get("video")).folder, q.get("kind", ""), q.get("name", ""))
                return str(path if url.path == "/file" else thumb(path))
        except (ValueError, KeyError, SystemExit):
            return missing
        name = url.path.lstrip("/") or "index.html"
        return str(PAGE / name) if name in {p.name for p in PAGE.iterdir()} else missing


def main() -> None:
    ap = argparse.ArgumentParser(prog="ratchet dashboard", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--no-open", action="store_true", help="don't open the browser")
    ap.add_argument("--refresh", action="store_true", help="fetch new numbers and stop")
    a = ap.parse_args()
    if a.refresh:
        if problems := refresh():
            sys.exit("\n".join(problems))
        print("numbers are up to date")
        return
    if not (WORKSPACE / "videos").is_dir():
        sys.exit(f"no videos/ in {WORKSPACE}: run this inside a workspace, or make one with ratchet init")
    server = listen(Dashboard, a.port)
    address = f"http://localhost:{a.port}"
    print(f"{address}   (Ctrl+C stops it)")
    if not a.no_open:
        webbrowser.open(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print()


if __name__ == "__main__":
    main()
