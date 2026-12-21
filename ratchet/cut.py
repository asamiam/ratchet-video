"""From script windows to EDL ranges.

Take: the creator's own footage. A window = (start of first word, end of last word) in the source; fillers and false
starts are simply left out of the windows. Edges come from the loudness envelope, never raw ASR times
(word ends run early), and never reach into a neighbouring unused word.
Clip: someone else's video (fixed windows, their own framing / burned-in captions).
"""
from __future__ import annotations

from dataclasses import dataclass, field

STEP = 0.01  # envelope resolution (envelope.py)


@dataclass(frozen=True)
class Take:
    name: str                      # EDL source name = file stem (transcripts/<name>.json)
    file: str                      # relative to edit/
    phone: tuple = ()              # source spans with a phone held up: wider crop so face AND phone fit
    ghosts: tuple = ()             # ASR word starts with no sound under them
    word_fixes: dict = field(default_factory=dict)  # word start -> replacement ("" drops the word)
    keep_gap: float = 0.55         # pause inside a window up to this plays real time; longer ones are cut
    pre: float = 0.12              # before the first word of a phrase
    post: float = 0.22             # after the last word of an item
    pause_pre: float = 0.10        # tight join where a long pause was cut (>= 0.1: the 30ms fade never eats an onset)
    pause_post: float = 0.05

    def words(self, words: list[dict]) -> list[dict]:
        return [w for w in words if w.get("type", "word") == "word" and not any(abs(w["start"] - g) < 0.02 for g in self.ghosts)]


@dataclass(frozen=True)
class Clip:
    name: str
    file: str
    vf: str = ""                   # e.g. scale a small source up to the frame
    pre: float = 0.10
    post: float = 0.30             # air after them before the answer
    join_pre: float = 0.05         # windows spliced inside one line
    join_post: float = 0.06
    captions: bool = False         # they carry their own
    gain_db: float = 0.0


@dataclass(frozen=True)
class Reused:
    """A line taken from another video's finished cut: its ranges as they are, edges already placed."""
    name: str
    file: str
    ranges: list = field(default_factory=list)
    word_fixes: dict = field(default_factory=dict)      # already keyed "<source>@<word start>"


def quiet_run(db, thr: float, t: float, step: int, need: float, limit: float) -> float:
    """From t, walk the envelope (step -1 back / +1 forward) to the first run of `need` s below thr;
    returns where that quiet starts (seen from t). None within `limit` s -> t +- limit."""
    i, run = round(t / STEP), 0
    for k in range(round(limit / STEP)):
        j = i + step * k
        if not 0 <= j < len(db):
            break
        run = run + 1 if db[j] < thr else 0
        if run * STEP >= need:
            return (j - step * (run - 1)) * STEP
    return t + step * limit


def _islands(ws: list[dict], join: float = 0.45) -> list[list[float]]:
    isl: list[list[float]] = []
    for w in ws:
        if isl and w["start"] - isl[-1][1] < join:
            isl[-1][1] = w["end"]
        else:
            isl.append([w["start"], w["end"]])
    return isl


def take_ranges(take: Take, windows, words: list[dict], db, thr: float, hold: float = 0.0) -> list[dict]:
    """Windows of one script item -> ranges. hold = silent seconds added after the item (time to read a screen)."""
    words = take.words(words)
    out: list[dict] = []
    for a, b in windows:
        ws = [w for w in words if a - 0.01 <= w["start"] <= b + 0.01]
        isl = _islands(ws)
        for k, (s0, e0) in enumerate(isl):
            cut_before = k and s0 - isl[k - 1][1] > take.keep_gap
            s = quiet_run(db, thr, s0, -1, 0.06, 0.3) - (take.pause_pre if cut_before else take.pre)
            e = quiet_run(db, thr, e0, +1, 0.10, 0.4)
            if k + 1 < len(isl) and isl[k + 1][0] - e0 <= take.keep_gap:
                e = isl[k + 1][0] - take.pre
            else:
                e += take.post if k + 1 == len(isl) else take.pause_post
            prev_end = max([w["end"] for w in words if w["end"] <= s0 + 0.01 and w["start"] < s0 - 0.01] or [0])
            next_start = min([w["start"] for w in words if w["start"] >= e0 - 0.01 and w["start"] > s0 and w not in ws] or [1e9])
            s, e = max(s, prev_end + 0.03), min(e, next_start - 0.05)
            if out and out[-1]["_w"] == (a, b) and abs(out[-1]["end"] - s) < 0.02:
                out[-1]["end"] = round(e, 2)
            else:
                out.append({"source": take.name, "start": round(max(s, 0), 2), "end": round(e, 2), "_w": (a, b)})
    out[-1]["end"] = round(out[-1]["end"] + hold, 2)
    for r in out:
        del r["_w"]
    return out


def clip_ranges(clip: Clip, windows) -> list[dict]:
    """Windows (start, end[, end pad]) of a clip line. A 3rd value overrides the end pad where their next
    word follows right away."""
    last = len(windows) - 1
    return [{"source": clip.name,
             "start": round(max(w[0] - (clip.pre if k == 0 else clip.join_pre), 0), 2),
             "end": round(w[1] + (w[2] if len(w) > 2 else clip.post if k == last else clip.join_post), 2),
             "vf": clip.vf, "captions": clip.captions, "gain_db": clip.gain_db}
            for k, w in enumerate(windows)]
