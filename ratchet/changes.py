"""Edits made on the dashboard, kept beside the spec instead of in it: edit/page_<ver>.json, laid over video.py at build.

  {"order": ["hook", "reuse_1", "payoff"],          lines in the order they play
   "removed": ["fear"],                             lines left out
   "reused": {"reuse_1": {"video": "Morning Routine", "ranges": [...]}},   a line taken from another video's cut
   "notes": {"hook": "too slow", "": "about the whole video"}}       for whoever edits next; no effect on the cut

Delete the file (or send {}) and the cut is exactly what video.py says.
"""
from __future__ import annotations

import json
import re
import shutil
from pathlib import Path

from .cut import Reused

KEEP = ("start", "end", "vf", "speed", "zoom", "captions", "gain_db")     # of a reused range: how it looks and sounds


def path(edit: Path, ver: str) -> Path:
    if not re.fullmatch(r"[\w-]+", ver):
        raise ValueError(f"not a version name: {ver!r}")
    return edit / f"page_{ver}.json"


def load(edit: Path, ver: str) -> dict:
    p = path(edit, ver)
    return json.loads(p.read_text()) if p.exists() else {}


def save(edit: Path, ver: str, changes: dict) -> None:
    p, tmp = path(edit, ver), path(edit, ver).with_suffix(".tmp")
    kept = {k: v for k, v in check(changes).items() if v}
    if kept:
        tmp.write_text(json.dumps(kept, indent=1, ensure_ascii=False) + "\n")
        tmp.replace(p)
    else:
        p.unlink(missing_ok=True)


def check(changes: dict) -> dict:
    """The changes, or ValueError saying what is malformed."""
    def names(x):
        return isinstance(x, list) and all(isinstance(n, str) for n in x)

    def seconds(x):
        return isinstance(x, list) and len(x) == 2 and all(isinstance(t, (int, float)) for t in x) and 0 <= x[0] < x[1]

    def reused(x):
        return (isinstance(x, dict) and isinstance(x.get("video"), str) and isinstance(x.get("ranges"), list) and x["ranges"]
                and all(isinstance(r, dict) and isinstance(r.get("source"), str) and seconds([r.get("start"), r.get("end")]) for r in x["ranges"]))
    each = {"reused": reused, "notes": lambda x: isinstance(x, str)}
    if not isinstance(changes, dict) or (extra := set(changes) - {"order", "removed", *each}):
        raise ValueError(f"not page changes: {extra if isinstance(changes, dict) else changes!r}")
    for key in ("order", "removed"):
        if not names(changes.get(key, [])):
            raise ValueError(f"{key} must be a list of line names")
    for key, ok in each.items():
        for name, value in changes.get(key, {}).items():
            if not ok(value):
                raise ValueError(f"{key} of {name!r} is malformed: {value!r}")
    return changes


def edits_cut(changes: dict) -> bool:
    return any(changes.get(k) for k in ("order", "removed", "reused"))


def arrange(names: list[str], order: list[str], removed: list[str]) -> list[str]:
    """names in the saved order. A line added to video.py since then goes after the line it follows there."""
    out = [n for n in dict.fromkeys(order) if n in names and n not in removed]
    for i, n in enumerate(names):
        if n not in out and n not in removed:
            before = next((p for p in reversed(names[:i]) if p in out), None)
            out.insert(out.index(before) + 1 if before else 0, n)
    return out


def reuse(name: str, taken: dict, edit: Path, edit_of) -> Reused:
    """The line as a source of this video. Its transcript is copied in, so its captions work here too."""
    home = edit_of(taken["video"])
    if home is None:
        raise ValueError(f"{name}: no video called {taken['video']!r} any more")
    source = taken["ranges"][0]["source"]
    edls = [json.loads(p.read_text()) for p in sorted(home.glob("edl_*.json"))]
    edl = next((e for e in edls if source in e["sources"]), None)
    if edl is None:
        raise ValueError(f"{name}: {taken['video']} no longer uses {source!r}")
    here = f"{taken['video']} - {source}"
    words, copy = home / "transcripts" / f"{source}.json", edit / "transcripts" / f"{here}.json"
    if words.exists() and not copy.exists():
        copy.parent.mkdir(exist_ok=True)
        shutil.copy(words, copy)
    fixes = {f"{here}@{k.rsplit('@', 1)[1]}": v for k, v in edl.get("word_fixes", {}).items() if k.rsplit("@", 1)[0] == source}
    return Reused(here, str((home / edl["sources"][source]).resolve()),
                  [{"source": here, **{k: r[k] for k in KEEP if k in r}} for r in taken["ranges"]], fixes)


def apply(script: list[tuple], changes: dict, edit: Path, edit_of) -> list[tuple]:
    """script: (source, windows, name, hold) per line -> the same, as changed on the page."""
    lines = {name: (src, wins, name, hold) for src, wins, name, hold in script}
    if len(lines) < len(script):
        raise ValueError("two lines in SCRIPT share a name; give each its own to edit them on the page")
    for name, taken in changes.get("reused", {}).items():
        lines[name] = (reuse(name, taken, edit, edit_of), None, name, 0)
    out = [lines[name] for name in arrange(list(lines), changes.get("order", []), changes.get("removed", []))]
    if not out:
        raise ValueError("every line is removed")
    return out
