"""One video version, end to end: spec -> EDL + beats -> base render -> overlays -> captions -> final -> storyboard.

Files in edit/, per version <ver>: edl_<ver>.json, beats_<ver>.json, base_<ver>.mp4, animations/<ver>/,
captions_<ver>.ass, final_<ver>.mp4, storyboard_edl_<ver>.html.
"""
from __future__ import annotations

import json
from pathlib import Path

from . import changes
from .library import edit_of
from .spec import build as build_edl, load, version
from .layout import mix
from .timeline import out_len


def cut(folder: Path, ver: str, verbose: bool = False) -> tuple[dict, dict]:
    spec = load(folder)
    ed = spec.EDIT
    try:
        edl, beats = build_edl(spec, ver, changes.load(ed, ver), edit_of)
    except ValueError as e:
        raise SystemExit(f"{changes.path(ed, ver).name}: {e}") from e
    (ed / f"beats_{ver}.json").write_text(json.dumps(beats, indent=1))
    (ed / f"edl_{ver}.json").write_text(json.dumps(edl, indent=1))
    rate = getattr(spec, "RATE", "30/1")
    print(f"edl_{ver}.json: {len(edl['ranges'])} ranges, {edl['total_duration_s']:.1f}s")
    if verbose:
        off = 0.0
        for n, r in enumerate(edl["ranges"], 1):
            print(f"  {n:3d} out {off:6.2f}  {r['beat']:10s} {r['source'][:10]:10s} {r['start']:7.2f}-{r['end']:7.2f}")
            off += out_len(r, rate)
    return edl, beats


def build(folder: Path, ver: str = "mobile", until: str = "final", preview: bool = False, verbose: bool = False) -> Path:
    from .captions import write_ass
    from .overlays import Overlays
    from .render import finish, render_base
    from .storyboard import write as storyboard

    folder = Path(folder).resolve()
    spec = load(folder)
    ed, v = spec.EDIT, version(spec, ver)
    edl, beats = cut(folder, ver, verbose)
    edl_path = ed / f"edl_{ver}.json"
    if until == "cut":
        return edl_path
    base = ed / f"base_{ver}.mp4"
    rendered = []
    def render():  # noqa: E306  once, after the window layout knows which lines sit under a graphic
        if not rendered:
            rendered.append(render_base(edl, ed, base, preview=preview))
        return base
    if until == "base":
        return render()
    o = Overlays(spec, ver, edl, beats, render)
    if hasattr(spec, "overlays"):
        edl["overlays"] = [entry for entry in spec.overlays(o) if entry]
    if v.layout == "window":
        mix(edl["ranges"], edl["overlays"], getattr(spec, "RATE", "30/1"), getattr(spec, "FRAMING", {}))
    render()
    for job in o.later:
        job()
    preset, margin_v = v.captions
    subs = write_ass(edl, ed, ed / f"captions_{ver}.ass", preset, margin_v)
    edl_path.write_text(json.dumps(edl, indent=1))
    final = finish(base, edl, ed, ed / f"final_{ver}.mp4", subs)
    storyboard(edl_path, final)
    return final
