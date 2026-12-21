"""Pack all transcripts in <edit>/transcripts/ into one readable markdown.

Groups word-level entries into phrase-level lines, breaking on any silence
>= 0.5s OR speaker change. Each phrase gets a [start-end] prefix. This is
the PRIMARY artifact the editor sub-agent reads to pick cuts — it fits one
hour of takes in a tenth the tokens of raw JSON and gives
word-boundary precision from text alone.

Output: <edit>/takes_packed.md

Usage:
    python -m ratchet.pack --edit-dir <edit_dir>
    python -m ratchet.pack --edit-dir <edit_dir> --silence-threshold 0.5
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path


def format_time(seconds: float) -> str:
    """Format a time in seconds as "NNN.NN" with fixed 6-char width for alignment."""
    return f"{seconds:06.2f}"


def format_duration(seconds: float) -> str:
    """Format a duration as "Ms" or "Mm SSs"."""
    if seconds < 60:
        return f"{seconds:.1f}s"
    m = int(seconds // 60)
    s = seconds - m * 60
    return f"{m}m {s:04.1f}s"


def phrase_text(words: list[dict]) -> str:
    """The words as one line; audio events like laughter in brackets."""
    parts = []
    for w in words:
        text = (w.get("text") or "").strip()
        is_event = w.get("type") == "audio_event" and not text.startswith("(")
        parts.append(f"({text})" if text and is_event else text)
    return re.sub(r" ([,.?!])", r"\1", " ".join(p for p in parts if p))


def group_into_phrases(words: list[dict], silence_threshold: float = 0.5) -> list[dict]:
    """Split a word list on silences >= threshold and on speaker changes -> [{start, end, text, speaker_id}]."""
    groups: list[list[dict]] = []
    for w in words:
        if w.get("type") == "spacing" or w.get("start") is None:
            continue
        last = groups[-1][-1] if groups else None
        speakers = {x.get("speaker_id") for x in (last, w) if x} - {None}
        if last is None or len(speakers) > 1 or w["start"] - last.get("end", last["start"]) >= silence_threshold:
            groups.append([])
        groups[-1].append(w)
    return [{"start": g[0]["start"], "end": g[-1].get("end", g[-1]["start"]), "text": text, "speaker_id": g[0].get("speaker_id")}
            for g in groups if (text := phrase_text(g))]


def pack_one_file(json_path: Path, silence_threshold: float) -> tuple[str, float, list[dict]]:
    """(name, duration, phrases) of one transcript file."""
    phrases = group_into_phrases(json.loads(json_path.read_text()).get("words", []), silence_threshold)
    return json_path.stem, phrases[-1]["end"] - phrases[0]["start"] if phrases else 0.0, phrases


def render_markdown(entries: list[tuple[str, float, list[dict]]], silence_threshold: float) -> str:
    lines = ["# Packed transcripts", "",
             f"Phrase-level, grouped on silences ≥ {silence_threshold:.1f}s or speaker change.",
             "Use `[start-end]` ranges to address cuts in the EDL.", ""]
    for name, duration, phrases in entries:
        lines.append(f"## {name}  (duration: {format_duration(duration)}, {len(phrases)} phrases)")
        for p in phrases:
            speaker = p["speaker_id"]
            tag = "" if speaker is None else f" S{str(speaker).removeprefix('speaker_')}"
            lines.append(f"  [{format_time(p['start'])}-{format_time(p['end'])}]{tag} {p['text']}")
        lines += [] if phrases else ["  _no speech detected_"]
        lines.append("")
    return "\n".join(lines)


def main() -> None:
    ap = argparse.ArgumentParser(description="Pack transcripts into takes_packed.md")
    ap.add_argument("--edit-dir", type=Path, required=True, help="Edit directory containing transcripts/")
    ap.add_argument(
        "--silence-threshold",
        type=float,
        default=0.5,
        help="Break phrases on silences >= this (seconds). Default 0.5.",
    )
    ap.add_argument(
        "-o", "--output",
        type=Path,
        default=None,
        help="Output path (default: <edit-dir>/takes_packed.md)",
    )
    args = ap.parse_args()

    edit_dir = args.edit_dir.resolve()
    transcripts_dir = edit_dir / "transcripts"
    if not transcripts_dir.is_dir():
        sys.exit(f"no transcripts directory at {transcripts_dir}")

    json_files = sorted(transcripts_dir.glob("*.json"))
    if not json_files:
        sys.exit(f"no .json files in {transcripts_dir}")

    entries = [pack_one_file(p, args.silence_threshold) for p in json_files]
    markdown = render_markdown(entries, args.silence_threshold)

    out_path = args.output or (edit_dir / "takes_packed.md")
    out_path.write_text(markdown, encoding="utf-8")

    total_phrases = sum(len(e[2]) for e in entries)
    total_duration = sum(e[1] for e in entries)
    kb = out_path.stat().st_size / 1024
    print(f"packed {len(entries)} transcripts → {out_path}")
    print(f"  {total_phrases} phrases, {format_duration(total_duration)} total runtime")
    print(f"  {kb:.1f} KB")


if __name__ == "__main__":
    main()
