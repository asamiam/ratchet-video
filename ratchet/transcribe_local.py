"""Speech to text on this computer: faster-whisper -> one JSON file of words per video.

Writes <edit_dir>/transcripts/<stem>.json with {"words": [{text,start,end,type,speaker_id}]}
(the format every later step reads). A video already transcribed is skipped.

Usage:
    python -m ratchet.transcribe_local <video_or_dir> [--model large-v3] [--edit-dir DIR]
"""
from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from . import models
from .media import speech_audio
from .paths import edit_dir

VIDEO_EXT = {".mov", ".mp4", ".mkv", ".m4v", ".webm", ".avi"}
# Primes Whisper to keep disfluencies instead of normalizing them away (Hard Rule 8).
FILLER_PROMPT = "Umm, so, uh, I- I mean, like, you know, hmm. Okay, so, um, let me- let me try that again."


def to_words(segments) -> list[dict]:
    out, prev_end = [], None
    for seg in segments:
        for w in seg.words or []:
            if prev_end is not None and w.start > prev_end:
                out.append({"text": " ", "start": prev_end, "end": w.start, "type": "spacing", "speaker_id": "speaker_0"})
            out.append({"text": w.word.strip(), "start": round(w.start, 3), "end": round(w.end, 3),
                        "type": "word", "speaker_id": "speaker_0", "logprob": round(w.probability, 3)})
            prev_end = w.end
    return out


def transcribe(video: Path, edit_dir: Path, model) -> Path:
    out = edit_dir / "transcripts" / f"{video.stem}.json"
    if out.exists():
        print(f"cached: {out.name}")
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    t = time.time()
    segs, _ = model.transcribe(speech_audio(video), language="en", word_timestamps=True, initial_prompt=FILLER_PROMPT,
                               condition_on_previous_text=False, vad_filter=True, vad_parameters={"min_silence_duration_ms": 500})
    words = to_words(segs)
    text = " ".join(w["text"] for w in words if w["type"] == "word")
    out.write_text(json.dumps({"language_code": "en", "text": text, "words": words, "engine": "faster-whisper"}, indent=1))
    print(f"saved: {out.name}  {sum(w['type'] == 'word' for w in words)} words  {time.time() - t:.0f}s")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("--model", default="large-v3", choices=models.WHISPER)
    ap.add_argument("--edit-dir", type=Path)
    a = ap.parse_args()
    vids = sorted(p for p in a.src.iterdir() if p.suffix.lower() in VIDEO_EXT) if a.src.is_dir() else [a.src]
    edit = a.edit_dir or edit_dir(a.src if a.src.is_dir() else a.src.parent)
    model = models.speech(a.model, device="cpu", cpu_threads=8)
    for v in vids:
        transcribe(v, edit, model)


if __name__ == "__main__":
    main()
