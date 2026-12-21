"""Render a motion template (kit/motion/*.html + the theme's motion/*.html, HyperFrames) to a transparent overlay.

Templates: stat_card, stamp, badge, lower_third, header, tag, kinetic, steps (alpha .mov), end_card (opaque).
Colours/font come from the theme (ratchet.theme): each render runs in a staging folder holding the core templates, the
theme's templates (same name = replace), its assets/ and brand.css = core rules + theme variables + theme brand.css.

Usage: python -m ratchet.motion <template> --ver desktop|mobile --dur 3.0 [--vars '{"value": "0.7-1 g"}'] -o out.mov
       python -m ratchet.motion --list          (templates + their variables)
Output: ProRes 4444 with alpha at 30 fps, ready as an EDL overlay (render.py shifts it to start_in_output).
"""
from __future__ import annotations

import argparse
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import theme
from .paths import CACHE, MOTION, THEME
HF = "hyperframes@0.9.64"  # pinned: same release = same pixels; bump via `npx hyperframes@latest upgrade --project .`
SIZE = {"desktop": (1920, 1080), "mobile": (1080, 1920)}


def sources() -> list[Path]:
    """Template files by name, the theme's replacing the core's."""
    found = {f.stem: f for d in (MOTION, THEME and THEME / "motion") if d and d.exists() for f in d.glob("*.html")}
    return [found[k] for k in sorted(found) if not k.startswith("_")]


def stage(cache: Path = CACHE) -> Path:
    cache.mkdir(parents=True, exist_ok=True)
    d = Path(tempfile.mkdtemp(prefix="motion_", dir=cache))  # own folder per render: parallel renders don't collide
    for f in MOTION.iterdir():
        if f.is_file():
            shutil.copy(f, d)
    for f in sources():
        shutil.copy(f, d)
    if THEME and (THEME / "assets").exists():
        (d / "assets").symlink_to((THEME / "assets").resolve())
    extra = (THEME / "brand.css").read_text() if THEME and (THEME / "brand.css").exists() else ""
    (d / "brand.css").write_text((MOTION / "brand.css").read_text() + theme.css() + extra)
    return d


def unstage(d: Path) -> None:
    shutil.rmtree(d)  # the assets symlink is removed, not followed


def templates() -> dict[str, list]:
    out = {}
    for f in sources():
        m = re.search(r"data-composition-variables='(.*?)'>", f.read_text(), re.S)
        out[f.stem] = json.loads(m[1]) if m else []
    return out


def render(name: str, ver: str, dur: float, vars_: dict, out: Path) -> Path:
    src = next((f for f in sources() if f.stem == name), None)
    if not src:
        sys.exit(f"no template {name}; have: {', '.join(templates())}")
    w, h = SIZE[ver]
    html = src.read_text()
    html = re.sub(r'data-duration="[\d.]+"', f'data-duration="{dur:g}"', html)
    html = html.replace('data-width="1920" data-height="1080"', f'data-width="{w}" data-height="{h}"')
    d = stage()
    (d / f"_{name}_{ver}.html").write_text(html)
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        subprocess.run(["npx", "--yes", HF, "render", ".", "-c", f"_{name}_{ver}.html", "--format", "mov", "--fps", "30",
                        "--variables", json.dumps(vars_), "--strict-variables", "--quiet", "-o", str(out.resolve())],
                       cwd=d, check=True)
    finally:
        unstage(d)
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("template", nargs="?")
    ap.add_argument("--ver", choices=SIZE, default="desktop")
    ap.add_argument("--dur", type=float, default=3.0)
    ap.add_argument("--vars", default="{}")
    ap.add_argument("-o", "--output", type=Path)
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if a.list or not a.template:
        for k, vs in templates().items():
            print(f"{k}: " + ", ".join(f"{v['id']}={v['default']!r}" for v in vs))
        return
    print(render(a.template, a.ver, a.dur, json.loads(a.vars), a.output or Path(f"{a.template}_{a.ver}.mov")))


if __name__ == "__main__":
    main()
