"""Every video in the workspace, by name: where its edit, its finished files and its lines are.

A video is a dated folder, "videos/<in progress|published>/<YYYY-MM-DD> <Name>". The same name in both places is one
video (`ratchet publish --keep` leaves the edit where it was and copies the finished files over).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

from .paths import WORKSPACE
from .timeline import edl_rate, out_len

DATED = re.compile(r"(\d{4}-\d{2}-\d{2}) (.+)")


@dataclass
class Video:
    name: str
    started: str
    posted: str | None = None
    folder: Path = Path()                               # the one being edited
    published: list[Path] = field(default_factory=list)  # finished files

    @property
    def edit(self) -> Path:
        return self.folder / "edit"

    def versions(self) -> list[str]:
        """Versions with a cut, the everyday one first."""
        found = sorted(p.stem.removeprefix("edl_") for p in self.edit.glob("edl_*.json"))
        return sorted(found, key=lambda v: (v != "mobile", not (self.edit / f"final_{v}.mp4").exists(), v))

    def render(self, ver: str) -> Path | None:
        p = self.edit / f"final_{ver}.mp4"
        return p if p.exists() else None

    @property
    def editable(self) -> bool:
        """Its cut comes from a spec, so it can be changed and built again."""
        return (self.edit / "video.py").exists()


def videos(root: Path = WORKSPACE) -> dict[str, Video]:
    found: dict[str, Video] = {}
    for folder in sorted((root / "videos").glob("*/*/")):
        m = DATED.fullmatch(folder.name)
        if not m or folder.parent.name not in ("in progress", "published"):
            continue
        v = found.setdefault(m[2], Video(m[2], m[1], folder=folder))
        if folder.parent.name == "published":
            v.posted = m[1]
            v.published = sorted((folder / "publish").glob("*.mp4"))
        if (folder / "edit").is_dir():
            v.folder = folder
    return found


def edit_of(name: str) -> Path | None:
    v = videos().get(name)
    return v.edit if v else None


def lines(edl: dict, edit: Path, by_beat: bool) -> list[dict]:
    """The cut as the lines of its script: neighbouring ranges of one beat together (by_beat), else one per range.
    Each: name, source, ranges, out (start in the finished video), len, words [text, start, end]."""
    from .captions import load_words, words_for_range
    rate, out, at = edl_rate(edl, edit), [], 0.0
    words = {s: load_words(edl, s, edit, snap_audio=False) for s in {r["source"] for r in edl["ranges"]}}
    for r in edl["ranges"]:
        name, length = r.get("beat"), out_len(r, rate)
        if not (by_beat and out and out[-1]["name"] == name and out[-1]["source"] == r["source"]):
            out.append({"name": name if by_beat else f"clip {len(out) + 1}", "source": r["source"], "ranges": [], "out": at, "len": 0.0, "words": []})
        line = out[-1]
        line["ranges"].append(r)
        line["len"] += length
        line["words"] += [[w["text"], w["start"], w["end"]]
                          for w in words_for_range(words[r["source"]], r["source"], r["start"], r["end"], edl.get("word_fixes", {}))]
        at += length
    return out


def cut(v: Video, ver: str) -> dict:
    """The edit list of a version as last built."""
    p = v.edit / f"edl_{ver}.json"
    if ver not in v.versions():
        raise ValueError(f"{v.name} has no version {ver!r}")
    return json.loads(p.read_text())
