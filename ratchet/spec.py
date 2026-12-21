"""A video = its spec, edit/video.py: plain data, changed between rounds.

    from ratchet.cut import Clip, Take
    ME = Take("speaking", "../footage/speaking.mov", phone=[(51.4, 54.4)])
    THEM = Clip("interview", "../resources/interview.mp4", vf="scale=1080:1920")
    SCRIPT = [(THEM, [(0.0, 3.34)], "question"),       # (source, windows, item name[, hold s])
              (ME, [(16.03, 18.31)], "answer")]
    ANCHORS = {"credit": (THEM, 0.0, 3.34)}           # overlay name -> (source, start, end|None)
    VERSIONS = {"mobile": Version(), "x": Version(drop={(118.53, 119.94)}),
                "window": Version(layout="window", captions=("window", None))}
    EDL = {"grade": "neutral_punch"}                    # extra EDL fields
    def overlays(o): ...                                # ratchet.overlays.Overlays -> list of overlay entries

build(spec, ver) -> (edl, beats); edl_<ver>.json / beats_<ver>.json are written by the pipeline.
build(spec, ver, changes) lays the dashboard's edits (ratchet.changes) over the script first.
"""
from __future__ import annotations

import importlib.util
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType

from . import changes as page
from .cut import Clip, Reused, Take, clip_ranges, take_ranges
from .framing import phone_crop, vertical_crop

RATE = "30/1"


@dataclass(frozen=True)
class Version:
    """One cut of the video (mobile, x, ...)."""
    drop: set = field(default_factory=set)      # windows left out of this cut
    hold: dict = field(default_factory=dict)    # item name -> hold seconds (overrides the script)
    layout: str = "full"                        # "full" | "window" (ratchet.layout)
    theme: str = "dark"                         # window layout background
    captions: tuple = ("vertical", 640)         # captions.py preset, margin_v (None = preset's)


def load(folder: Path) -> ModuleType:
    p = Path(folder) / "edit" / "video.py"
    s = importlib.util.spec_from_file_location(f"video_spec_{abs(hash(str(p)))}", p)
    m = importlib.util.module_from_spec(s)
    s.loader.exec_module(m)
    m.FOLDER = Path(folder).resolve()
    m.EDIT = m.FOLDER / "edit"
    return m


def script_for(script: list, v: Version) -> list[tuple]:
    out = []
    for src, wins, name, *hold in script:
        wins = [w for w in wins if tuple(w) not in v.drop]
        if wins:
            out.append((src, wins, name, v.hold.get(name, hold[0] if hold else 0)))
    return out


def word_fixes(script) -> dict:
    """Every take's ASR fixes, keyed "<source>@<word start>" (takes cut from one file share its fixes)."""
    return {f"{t.name}@{at:.2f}": fix for t, *_ in script if isinstance(t, Take) for at, fix in t.word_fixes.items()}


def version(spec: ModuleType, ver: str) -> Version:
    vs = getattr(spec, "VERSIONS", {"mobile": Version()})
    if ver not in vs:
        raise SystemExit(f"no version {ver!r} in {spec.EDIT / 'video.py'}; have {', '.join(vs)}")
    return vs[ver]


class _Takes:
    """Lazy per-take caches: words, loudness envelope + threshold, eye track, frame size."""

    def __init__(self, edit: Path):
        self.edit, self._c = edit, {}

    def get(self, take: Take):
        if take.name not in self._c:
            import json
            from .envelope import envelope, speech_threshold
            from .eyes import track
            from .media import frame_size
            video = (self.edit / take.file).resolve()
            db = envelope(video, self.edit / "ae")
            words = json.loads((self.edit / "transcripts" / f"{take.name}.json").read_text())["words"]
            self._c[take.name] = (words, db, speech_threshold(db), track(video, self.edit / "faces"), frame_size(video))
        return self._c[take.name]


def _placed(anchors: dict, ranges: list[dict], rate: str) -> dict:
    """The anchors whose footage is still in the cut."""
    from .timeline import out_time
    return {k: (s, a, b) for k, (s, a, b) in anchors.items()
            if out_time(ranges, s, a, rate) is not None and (b is None or out_time(ranges, s, b, rate) is not None)}


def _line_ranges(src, wins, hold: float, v: Version, takes: _Takes) -> list[dict]:
    """One script line -> its ranges, framed for this version."""
    from .eyes import eyes_in
    if isinstance(src, (Clip, Reused)):
        rs = clip_ranges(src, wins) if isinstance(src, Clip) else [dict(r) for r in src.ranges]
        if v.layout != "full":
            for r in rs:
                r["layout"] = "full"
        return rs
    words, db, thr, pts, frame = takes.get(src)
    rs = take_ranges(src, wins, words, db, thr, hold)
    for r in rs:
        # a vertical frame already holds the phone
        phone = v.layout == "full" and frame[0] > frame[1] and any(r["start"] < b and a < r["end"] for a, b in src.phone)
        eyes = eyes_in(pts, r["start"], r["end"])
        r["vf"] = phone_crop(eyes or (0.47, 0.35), frame) if phone else vertical_crop(eyes or (0.5, 0.31), frame)
        if v.layout != "full":
            r["layout"] = v.layout
    return rs


def build(spec: ModuleType, ver: str, changes: dict | None = None, edit_of=None) -> tuple[dict, dict]:
    """edit_of: video name -> its edit/ folder, to find lines reused from other videos."""
    from .timeline import beats as beat_times, out_len
    v, rate, takes = version(spec, ver), getattr(spec, "RATE", RATE), _Takes(spec.EDIT)
    script = script_for(spec.SCRIPT, v)
    changed = bool(changes) and page.edits_cut(changes)
    lines = page.apply(script, changes, spec.EDIT, edit_of) if changed else script
    ranges, items, sources = [], [], {}
    for src, wins, name, hold in lines:
        sources[src.name] = src.file
        rs = _line_ranges(src, wins, hold, v, takes)
        for r in rs:
            r["beat"] = name
        items.append((name, len(ranges), len(ranges) + len(rs)))
        ranges += rs
    anchors = {k: (s.name, a, b) for k, (s, a, b) in getattr(spec, "ANCHORS", {}).items()}
    placed = _placed(anchors, ranges, rate) if changed else anchors
    b = beat_times(ranges, items, placed, rate)
    fixes = word_fixes(spec.SCRIPT)
    for src, *_ in lines:
        fixes |= src.word_fixes if isinstance(src, Reused) else {}
    edl = {"version": 1, "sources": sources, "ranges": ranges, "grade": "none", "reframe": False,
           **getattr(spec, "EDL", {}), "overlays": [], "subtitles": f"captions_{ver}.ass",
           "total_duration_s": round(sum(out_len(r, rate) for r in ranges), 2), "word_fixes": fixes}
    if v.layout != "full":
        edl["theme"] = v.theme
    if changed:     # gone: lines and anchors no longer in the cut, whose graphics are left out
        edl["page"] = {k: x for k, x in changes.items() if k != "notes"}
        edl["gone"] = sorted((anchors.keys() - placed.keys()) | ({name for *_, name, _ in script} - {name for name, *_ in items}))
    return edl, b
