"""EDL + transcripts -> .ass captions: 2-3 word UPPERCASE chunks, active word highlighted.

Also the plain master SRT (build_master_srt); same chunking and output-timeline math (Hard Rule 5), plus:
  - per-range "speed" respected
  - EDL "word_fixes": {"<source>@<word start>": "replacement"} for ASR mistakes ("" drops the word)
  - tokens like "%" / ".5" glue onto the previous word ("50 %" -> "50%")
  - per-range "caption_pos": [x, y] (bottom-centre of the line, play-res px) moves that range's captions,
    e.g. off a clip's own burned-in text
render.py burns .ass files without force_style, so the styling here wins.

Usage: python -m ratchet.captions <edl.json> -o master.ass [--preset vertical|social|window|landscape] [--res ..] [--margin-v ..] [--size ..]
Presets (explicit --res/--margin-v/--size override them):
  vertical  1080x1920, 74px, MarginV 95  -- YouTube Shorts/X, face cam at the bottom: captions under the chin
  social    1080x1920, 74px, MarginV 660 -- TikTok/Reels/FB: bottom ~20% is app UI, sit just above the face cam
  window    1080x1920, 62px, MarginV 790 -- window layout: small, just above the head peeking over the window
  landscape 1920x1080, 64px, MarginV 140
"""
from __future__ import annotations

import argparse
import json
import re
from functools import partial
from pathlib import Path

from . import theme
from .envelope import envelope, is_speech, offset, onset, speech_threshold
from .media import resolve_path
from .timeline import edl_rate, out_len
from .words import spoken_in

WHITE = "&H00FFFFFF&"
GREY = "&H00332B26&"  # dark grey words over a light screen (overlay "light": True), white edge


def ass_colour(hex_: str) -> str:
    """'#3CC8FF' -> '&H00FFC83C&' (ASS is BGR)."""
    r, g, b = theme.hex_rgb(hex_)
    return f"&H00{b:02X}{g:02X}{r:02X}&"


# theme.toml [captions] overrides: size scale, outline px + ASS colour (&HAABBGGRR), shadow px, blur (soft edges)
CAPTION_STYLE = {"scale": 1.0, "outline": 5, "outline_colour": "&H00000000", "shadow": 2, "blur": 0}
PRESETS = {"vertical": ("1080x1920", 95, 74), "social": ("1080x1920", 660, 74), "window": ("1080x1920", 790, 62), "landscape": ("1920x1080", 140, 64)}


# -------- Master SRT (Rule 5) ------------------------------------------------


PUNCT_BREAK = set(".,!?;:")


def _srt_timestamp(seconds: float) -> str:
    total_ms = int(round(seconds * 1000))
    h, rem = divmod(total_ms, 3600_000)
    m, rem = divmod(rem, 60_000)
    s, ms = divmod(rem, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


CHUNK_WORDS = 2         # target words per cue
CHUNK_MAX_WORDS = 3     # a too-short chunk may grow to this many words
CHUNK_MIN_S = 0.35      # a cue shorter than this reads as a flash
CHUNK_PAUSE_S = 0.3     # a gap this long between words ends the cue


def chunk_words(words: list[dict]) -> list[list[dict]]:
    """Group transcript words into caption cues.

    A cue closes on trailing punctuation or on a pause before the next word.
    Otherwise it closes at CHUNK_WORDS words, unless it would be on screen for
    less than CHUNK_MIN_S; then it takes up to CHUNK_MAX_WORDS words. So
    "does | is" across a pause stays split, and fast "what a" does not flash.
    """
    words = [w for w in words if (w.get("text") or "").strip()]
    chunks: list[list[dict]] = []
    current: list[dict] = []
    for i, w in enumerate(words):
        current.append(w)
        text = w["text"].strip()
        nxt = words[i + 1] if i + 1 < len(words) else None
        gap = (nxt["start"] - w["end"]) if nxt else 0.0
        dur = w["end"] - current[0]["start"]
        if (
            nxt is None
            or text[-1] in PUNCT_BREAK
            or gap >= CHUNK_PAUSE_S
            or len(current) >= CHUNK_MAX_WORDS
            or (len(current) >= CHUNK_WORDS and dur >= CHUNK_MIN_S)
        ):
            chunks.append(current)
            current = []
    return chunks


def build_master_srt(edl: dict, edit_dir: Path, out_path: Path, fps: str | None = None) -> None:
    """Build an output-timeline SRT from per-source transcripts.

    - phrase-aware ~2-word chunks (see chunk_words)
    - UPPERCASE text
    - Output times computed as word.start - segment_start + segment_offset
    """
    transcripts_dir = edit_dir / "transcripts"

    entries: list[tuple[float, float, str]] = []
    seg_offset = 0.0
    rate = edl_rate(edl, edit_dir, fps)

    for r in edl["ranges"]:
        src_name = r["source"]
        seg_start = float(r["start"])
        seg_end = float(r["end"])
        speed = float(r.get("speed", 1.0))
        seg_duration = out_len(r, rate)

        tr_path = transcripts_dir / f"{src_name}.json"
        if not tr_path.exists():
            print(f"  no transcript for {src_name}, skipping captions for this segment")
            seg_offset += seg_duration
            continue

        transcript = json.loads(tr_path.read_text())
        words_in_seg = spoken_in(transcript.get("words", []), seg_start, seg_end)

        for chunk in chunk_words(words_in_seg):
            local_start = max(seg_start, chunk[0].get("start", seg_start))
            local_end = min(seg_end, chunk[-1].get("end", seg_end))
            out_start = max(0.0, local_start - seg_start) / speed + seg_offset
            out_end = max(0.0, local_end - seg_start) / speed + seg_offset
            if out_end <= out_start:
                out_end = out_start + 0.4
            text = " ".join((w.get("text") or "").strip() for w in chunk)
            text = re.sub(r"\s+", " ", text).strip()
            # Strip trailing punctuation for cleaner uppercase look
            text = text.rstrip(",;:")
            text = text.upper()
            entries.append((out_start, out_end, text))

        seg_offset += seg_duration

    # Sort and write as SRT
    entries.sort(key=lambda e: e[0])
    lines: list[str] = []
    for i, (a, b, t) in enumerate(entries, start=1):
        lines.append(str(i))
        lines.append(f"{_srt_timestamp(a)} --> {_srt_timestamp(b)}")
        lines.append(t)
        lines.append("")
    out_path.write_text("\n".join(lines))
    print(f"master SRT → {out_path.name} ({len(entries)} cues)")



def ts(t: float) -> str:
    cs = int(round(t * 100))
    h, cs = divmod(cs, 360000)
    m, cs = divmod(cs, 6000)
    s, cs = divmod(cs, 100)
    return f"{h}:{m:02d}:{s:02d}.{cs:02d}"


def offset_silence(db, a: float, b: float, thr: float) -> float | None:
    """End of the last silent 10ms frame in [a, b] (= the speech onset after it), else None."""
    i, j = round(a / 0.01), round(b / 0.01)
    quiet = [k for k in range(max(i, 0), min(j, len(db) - 1) + 1) if db[k] < thr]
    return (quiet[-1] + 1) * 0.01 if quiet else None


def snap(words: list[dict], db, thr: float) -> list[dict]:
    """Whisper stretches word edges into neighbouring silence (starts run early after pauses).
    Move an edge that sits in silence onto the real speech onset/offset inside the word (10ms envelope)."""
    out, prev_end, prev_st = [], 0.0, -1.0
    for w in words:
        st, en = w["start"], w["end"]
        if not is_speech(db, st, thr):  # whole word may sit in the pause before it: look 0.4s past its end
            hit = onset(db, st, en + 0.4, thr)
            if hit is not None:
                en, st = max(en, hit + 0.1), hit
        else:  # starts late: pull back to the onset if speech began after the previous word ended
            back = offset_silence(db, max(prev_end, st - 0.5), st, thr)
            if back is not None:
                st = back
        st = max(st, prev_st + 0.08)  # two words snapped onto one onset must stay ordered
        prev_end, prev_st = en, st
        if not is_speech(db, en, thr):
            en = offset(db, st, en, thr) or en
        out.append({**w, "start": st, "end": max(en, st + 0.05)})
    return out


def fixed_text(word: dict, src: str, fixes: dict) -> str:
    """The word as shown: a fix is keyed by its ASR time (stable across align) or by the aligned time."""
    keys = (f"{src}@{word.get('asr_start', word['start']):.2f}", f"{src}@{word['start']:.2f}")
    return next((fixes[k] for k in keys if k in fixes), word["text"]).strip()


def words_for_range(words: list[dict], src: str, a: float, b: float, fixes: dict) -> list[dict]:
    """The words shown over src[a:b], fixes applied, split-off punctuation ("%", ",") joined to its word."""
    out: list[dict] = []
    for w in spoken_in(words, a, b):
        text = fixed_text(w, src, fixes)
        if out and out[-1]["text"] and text != "." and text.startswith(tuple("%.,!?")):
            out[-1] = {**out[-1], "text": out[-1]["text"] + text, "end": w["end"]}
        elif text:
            out.append({**w, "text": text})
    return out


def load_words(edl: dict, src: str, edit_dir: Path, snap_audio: bool) -> list[dict]:
    """A source's transcript words ([] without a transcript), snapped to the audio unless align.py already did."""
    path = edit_dir / "transcripts" / f"{src}.json"
    if not path.exists():
        return []
    data = json.loads(path.read_text())
    if not snap_audio or data.get("aligned"):
        return data["words"]
    db = envelope(resolve_path(edl["sources"][src], edit_dir), edit_dir / "ae")
    return snap(data["words"], db, speech_threshold(db))


def cue_events(chunk: list[dict], out_time, hilite: str, light: list[tuple[float, float]],
               pos: tuple | None = None) -> list[tuple[float, float, str]]:
    """One cue -> one event per word, that word highlighted; it pops in on the first. Grey text over light screens."""
    texts = [w["text"].rstrip(",;:").upper() for w in chunk]
    starts = [out_time(w["start"]) for w in chunk]
    ends = [*starts[1:], out_time(chunk[-1]["end"]) + 0.08]
    place = f"{{\\an2\\pos({pos[0]:.0f},{pos[1]:.0f})}}" if pos else ""
    events = []
    for i, (start, end) in enumerate(zip(starts, ends, strict=True)):
        if end <= start:
            continue
        grey = any(a <= start < b for a, b in light)
        base = GREY if grey else WHITE
        style = place + (r"{\fscx85\fscy85\t(0,90,\fscx100\fscy100)}" if i == 0 else "")
        style += f"{{\\c{GREY}\\3c{WHITE}}}" if grey else ""
        line = " ".join(f"{{\\c{hilite}}}{t}{{\\c{base}}}" if j == i else t for j, t in enumerate(texts))
        events.append((start, end, style + line))
    return events


def build(edl: dict, edit_dir: Path, snap_audio: bool = False, rate: str | None = None) -> list[tuple[float, float, str]]:
    """(start, end, ASS text) of every caption event, in output time."""
    rate = rate or edl_rate(edl, edit_dir)  # segment lengths are frame-quantized: sum those, not (b-a)/speed
    hilite = ass_colour(theme.get()["colors"]["caption"])
    light = [(o["start_in_output"], o["start_in_output"] + o["duration"]) for o in edl.get("overlays", []) if o.get("light")]
    sources = {r["source"] for r in edl["ranges"] if r.get("captions", True)}
    words = {src: load_words(edl, src, edit_dir, snap_audio) for src in sources}
    events: list[tuple[float, float, str]] = []
    offset = 0.0
    for r in edl["ranges"]:
        a, b, speed = float(r["start"]), float(r["end"]), float(r.get("speed", 1.0))
        shown = words_for_range(words[r["source"]], r["source"], a, b, edl.get("word_fixes", {})) if r.get("captions", True) else []
        out_time = partial(_out_time, a=a, b=b, speed=speed, offset=offset)
        for chunk in chunk_words(shown):
            events += cue_events(chunk, out_time, hilite, light, r.get("caption_pos"))
        offset += out_len(r, rate)
    events.sort(key=lambda e: e[0])
    # never stack two cues: each ends no later than the next begins
    nexts = [e[0] for e in events[1:]] + [float("inf")]
    return [(start, min(end, nxt), text) for (start, end, text), nxt in zip(events, nexts, strict=False)]


def _out_time(t: float, a: float, b: float, speed: float, offset: float) -> float:
    """Source time -> output time, for a range playing source a..b from `offset`."""
    return (min(max(t, a), b) - a) / speed + offset


def write_ass(edl: dict, edit_dir: Path, out: Path, preset: str = "vertical", margin_v: int | None = None,
              size: int | None = None, res: str | None = None, font: str | None = None, snap_audio: bool = True) -> Path:
    """House-style .ass captions for an EDL (preset values, explicit margin_v/size/res override)."""
    p_res, p_mv, p_size = PRESETS[preset]
    th = theme.get()
    font, cs = font or th["font"], {**CAPTION_STYLE, **th.get("captions", {})}
    res, margin_v, size = res or p_res, margin_v or p_mv, size or round(p_size * cs["scale"])
    w, h = res.split("x")
    ev = build(edl, edit_dir, snap_audio=snap_audio)
    style = {"Name": "Cap", "Fontname": font, "Fontsize": size, "PrimaryColour": "&H00FFFFFF", "SecondaryColour": "&H00FFFFFF",
             "OutlineColour": cs["outline_colour"], "BackColour": "&H64000000", "Bold": 1, "Italic": 0, "Underline": 0,
             "StrikeOut": 0, "ScaleX": 100, "ScaleY": 100, "Spacing": 1, "Angle": 0, "BorderStyle": 1, "Outline": cs["outline"],
             "Shadow": cs["shadow"], "Alignment": 2, "MarginL": 60, "MarginR": 60, "MarginV": margin_v, "Encoding": 1}
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {w}
PlayResY: {h}
WrapStyle: 2
ScaledBorderAndShadow: yes

[V4+ Styles]
Format: {", ".join(style)}
Style: {",".join(map(str, style.values()))}

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    blur = f"{{\\blur{cs['blur']:g}}}" if cs["blur"] else ""  # soft edge on the outline/shadow; the fill stays sharp
    out.write_text(head + "".join(f"Dialogue: 0,{ts(s)},{ts(e)},Cap,,0,0,0,,{blur}{t}\n" for s, e, t in ev))
    print(f"captions → {out} ({len(ev)} events)")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("edl", type=Path)
    ap.add_argument("-o", "--output", type=Path, required=True)
    ap.add_argument("--preset", choices=PRESETS, default="landscape")
    ap.add_argument("--res")
    ap.add_argument("--margin-v", type=int)
    ap.add_argument("--size", type=int)
    ap.add_argument("--font", help="default: the theme's font")
    ap.add_argument("--no-snap", action="store_true", help="keep raw ASR word times (default: snap to audio envelope)")
    a = ap.parse_args()
    write_ass(json.loads(a.edl.read_text()), a.edl.resolve().parent, a.output, a.preset, a.margin_v, a.size, a.res, a.font,
              snap_audio=not a.no_snap)


if __name__ == "__main__":
    main()
