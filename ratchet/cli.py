"""ratchet <command> ... : the one entry point.

  ratchet build "<video folder>" [--ver mobile|x|...|all] [--until cut|base|final] [--preview] [-v]
  ratchet serve "<video folder>" [--ver mobile] [--port 8765]     storyboard + notes server
  ratchet new|docx|publish ...    (ratchet.project)       ratchet transcribe "<folder>"
  ratchet thumbnail "<folder>"      ratchet motion <template> ...
  ratchet render|captions|storyboard <edl.json> ...    ratchet matte|sync|view|grade ...
  ratchet init "<folder>"     new workspace: ratchet.toml, videos/, a theme to make your own, CLAUDE.md
  ratchet score "<folder>"      how good is the script: 0-100 and its story-ladder level, with what to fix next
  ratchet results               do the scores track what published videos really did (results.csv)
  ratchet dashboard             videos, scores, results and a page editor, on this computer (ratchet.dashboard)
  ratchet notes [--wait]        notes and script messages the user sent from the dashboard (ratchet.notes)
  ratchet tetra                 optional: pull results.csv from your own Tetra goals
  ratchet setup [--check]       finish an install: tools, models, graphics renderer
Every tool also runs as python -m ratchet.<module>. Your own: <theme>/commands/<name>.py runs as ratchet <name>.
An installed package can add commands too: an entry point in the group "ratchet.commands".
"""
from __future__ import annotations

import argparse
import importlib
import runpy
import sys
from importlib.metadata import entry_points
from pathlib import Path

from .paths import THEME

TOOLS = {  # passthrough: ratchet <tool> args == python -m ratchet.<module> args
    "transcribe": "transcribe", "thumbnail": "thumbnail", "motion": "motion",
    "render": "render", "captions": "captions", "storyboard": "storyboard", "matte": "matte", "sync": "sync",
    "view": "timeline_view", "grade": "grade", "pack": "pack", "align": "align",
    "score": "score", "results": "results", "setup": "setup", "dashboard": "dashboard", "notes": "notes", "tetra": "tetra",
}
PROJECT = {"new": [], "docx": ["--docx"], "publish": ["--publish"]}


def main(argv: list[str] | None = None) -> None:
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] in ("-h", "--help"):
        sys.exit(__doc__)
    cmd, rest = argv[0], argv[1:]
    if cmd in TOOLS or cmd in PROJECT:
        mod = importlib.import_module(f"ratchet.{TOOLS.get(cmd, 'project')}")
        sys.argv = [f"ratchet {cmd}", *PROJECT.get(cmd, []), *rest]
        mod.main()
        return
    own = THEME / "commands" / f"{cmd}.py" if THEME else None
    if own and own.is_file():
        sys.path.insert(0, str(own.parent))
        sys.argv = [f"ratchet {cmd}", *rest]
        runpy.run_path(str(own), run_name="__main__")
        return
    for added in entry_points(group="ratchet.commands", name=cmd):
        sys.argv = [f"ratchet {cmd}", *rest]
        added.load()()
        return
    if cmd == "init":
        from .workspace import main as init
        sys.argv = ["ratchet init", *rest]
        init()
        return
    ap = argparse.ArgumentParser(prog=f"ratchet {cmd}")
    ap.add_argument("folder", type=Path)
    ap.add_argument("--ver", default="mobile")
    if cmd == "build":
        ap.add_argument("--until", choices=("cut", "base", "final"), default="final")
        ap.add_argument("--preview", action="store_true")
        ap.add_argument("-v", "--verbose", action="store_true")
        a = ap.parse_args(rest)
        from .pipeline import build
        from .spec import load
        vers = list(getattr(load(a.folder), "VERSIONS", {"mobile": None})) if a.ver == "all" else [a.ver]
        for ver in vers:
            print(f"== {ver} ==")
            print(build(a.folder, ver, a.until, a.preview, a.verbose))
    elif cmd == "serve":
        ap.add_argument("--port", type=int, default=8765)
        a = ap.parse_args(rest)
        from .storyboard import serve, write
        ed = a.folder.resolve() / "edit"
        out = write(ed / f"edl_{a.ver}.json", ed / f"final_{a.ver}.mp4")
        print(f"http://localhost:{a.port}/{out.name}")
        serve(out.parent, a.port, out.name)
    else:
        sys.exit(f"unknown command {cmd!r}\n{__doc__}")


if __name__ == "__main__":
    main()
