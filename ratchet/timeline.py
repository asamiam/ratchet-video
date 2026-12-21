"""Output-timeline math: frame-quantized segment lengths and the one frame rate of a render."""
from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from .media import parse_fps, probe_source_fps, resolve_path


def edl_rate(edl: dict, edit_dir: Path, fps: str | None = None) -> str:
    """The ONE output frame rate for a render: explicit fps, else the first source's rate."""
    if fps is not None:
        return parse_fps(str(fps))
    if edl.get("ranges"):
        return probe_source_fps(resolve_path(edl["sources"][edl["ranges"][0]["source"]], edit_dir)) or "24"
    return "24"


def frames_out(duration: float, speed: float, rate: str) -> int:
    return max(1, round(duration / speed * Fraction(rate)))


def out_len(r: dict, rate: str) -> float:
    """Output seconds of an EDL range, rounded to whole frames -- exactly what extract_segment writes.
    Every output-timeline sum (captions, overlays) must use this, not (end-start)/speed: segments are
    frame-quantized, and summing the unrounded length drifts ~1 frame per sped-up segment."""
    return float(frames_out(float(r["end"]) - float(r["start"]), float(r.get("speed", 1.0)), rate) / Fraction(rate))


def out_time(ranges: list[dict], src: str, t: float, rate: str) -> float | None:
    """Output time of source moment t: the first range of src holding it (or starting <= 0.2s after it)."""
    off = 0.0
    for r in ranges:
        if r["source"] == src and r["start"] - 0.2 <= t <= r["end"]:
            return off + max(0.0, t - r["start"])
        off += out_len(r, rate)
    return None


def beats(ranges: list[dict], items: list[tuple[str, int, int]], anchors: dict, rate: str) -> dict:
    """Output times for overlays. items: (name, first range, end range) per script item -> "item_<name>".
    anchors: name -> (source, start, end); end None = to the end of the item holding start."""
    starts = [0.0]
    for r in ranges:
        starts.append(starts[-1] + out_len(r, rate))
    b = {f"item_{n}": [round(starts[i0], 3), round(starts[i1], 3)] for n, i0, i1 in items}
    for k, (src, a, e) in anchors.items():
        ta = out_time(ranges, src, a, rate)
        if ta is None:
            raise ValueError(f"anchor {k}: {src}@{a} is not in the cut")
        if e is None:
            n = next(n for n, i0, i1 in items if any(r["source"] == src and r["start"] - 0.2 <= a <= r["end"] for r in ranges[i0:i1]))
            tb = b[f"item_{n}"][1]
        else:
            tb = out_time(ranges, src, e, rate)
        b[k] = [round(ta, 3), round(tb, 3)]
    b["total"] = round(starts[-1], 3)
    return b


def said(edl: dict, edit_dir: Path, rate: str) -> list[tuple[float, str]]:
    """(output time, word as captioned) for every word in the cut. Sources without a transcript say nothing."""
    from .captions import load_words, words_for_range
    words = {src: load_words(edl, src, edit_dir, snap_audio=False) for src in {r["source"] for r in edl["ranges"]}}
    out, off = [], 0.0
    for r in edl["ranges"]:
        for w in words_for_range(words[r["source"]], r["source"], r["start"], r["end"], edl.get("word_fixes", {})):
            out.append((off + max(0.0, w["start"] - r["start"]) / float(r.get("speed", 1.0)), w["text"]))
        off += out_len(r, rate)
    return out


def _norm(w: str) -> str:
    return "".join(c for c in w.lower() if c.isalnum())


def cue_times(ranges: list[dict], words: dict[str, list], beat: str, cues: list[str], rate: str) -> list[float]:
    """Output times of cue words spoken in `beat`, each matched after the previous one (words: source -> transcript
    words). Animations key their moves to these, so nothing is timed by hand. Raises if a cue isn't said."""
    hits, off = [], 0.0
    for r in ranges:
        if r["beat"] == beat:
            sp = float(r.get("speed", 1.0))
            hits += [(off + (w["start"] - r["start"]) / sp, _norm(w["text"])) for w in words.get(r["source"], [])
                     if w.get("type", "word") == "word" and r["start"] <= w["start"] < r["end"]]
        off += out_len(r, rate)
    out, i = [], 0
    for c in cues:
        while i < len(hits) and hits[i][1] != _norm(c):
            i += 1
        if i == len(hits):
            raise ValueError(f"cue {c!r} not spoken in {beat} (after {out[-1] if out else 'start'})")
        out.append(hits[i][0])
        i += 1
    return out
