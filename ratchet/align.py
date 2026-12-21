"""Forced-align transcript words to the audio (torchaudio MMS_FA / wav2vec2, local, open source).

Whisper's word timestamps drift 0.2-0.5s (starts land in the preceding pause or on the previous word's
tail). Forced alignment places each known word against the audio at 20ms resolution -- the WhisperX recipe.
Rewrites <edit>/transcripts/<stem>.json in place: text unchanged, start/end refined, ASR times kept as
asr_start/asr_end, top-level "aligned": true (cached: re-runs skip aligned files).

Usage: python -m ratchet.align <edit_dir> [--sources-dir <dir with the videos>]
"""
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import numpy as np
import torch

from . import models
from .media import speech_audio

SR = 16000  # what the alignment model expects
PHRASE_GAP = 0.5


def norm(text: str) -> str:
    return re.sub(r"[^a-z']", "", text.lower().replace("’", "'"))


def phrases(words: list[dict]) -> list[list[int]]:
    out: list[list[int]] = []
    for i, w in enumerate(words):
        if out and w["start"] - words[out[-1][-1]]["end"] < PHRASE_GAP:
            out[-1].append(i)
        else:
            out.append([i])
    return out


def align(words: list[dict], wav: torch.Tensor, model, tokenizer, aligner) -> int:
    """Refine word start/end in place. Returns number of words aligned."""
    n_al = 0
    groups = phrases(words)
    for gi, g in enumerate(groups):
        lo = words[groups[gi - 1][-1]]["end"] if gi else 0.0
        hi = words[groups[gi + 1][0]]["start"] if gi + 1 < len(groups) else wav.size(1) / SR
        s = max(lo, words[g[0]]["start"] - 0.4)
        e = min(hi, words[g[-1]]["end"] + 0.6)
        idx = [i for i in g if norm(words[i]["text"])]
        if not idx or e - s < 0.1:
            continue
        seg = wav[:, int(s * SR): int(e * SR)]
        with torch.inference_mode():
            emission, _ = model(seg)
        try:
            spans = aligner(emission[0], tokenizer([norm(words[i]["text"]) for i in idx]))
        except Exception as ex:  # e.g. more tokens than frames on a garbled phrase: keep ASR times
            print(f"    skip phrase @{s:.1f}s: {ex}")
            continue
        ratio = seg.size(1) / emission.size(1) / SR
        for i, sp in zip(idx, spans, strict=True):
            words[i]["start"] = round(s + sp[0].start * ratio, 3)
            words[i]["end"] = round(s + sp[-1].end * ratio, 3)
            n_al += 1
    # symbol-only tokens ("%", ".5") sit right after their aligned neighbour
    for i, w in enumerate(words):
        if not norm(w["text"]) and i:
            w["start"] = max(w["start"], words[i - 1]["end"])
            w["end"] = max(w["end"], w["start"] + 0.05)
    return n_al


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("edit_dir", type=Path)
    ap.add_argument("--sources-dir", type=Path, help="default: parent of edit_dir")
    a = ap.parse_args()
    src_dir = a.sources_dir or a.edit_dir.resolve().parent
    model, tokenizer, aligner = models.alignment()
    for tp in sorted((a.edit_dir / "transcripts").glob("*.json")):
        d = json.loads(tp.read_text())
        if d.get("aligned"):
            print(f"cached: {tp.name}")
            continue
        video = next((p for p in src_dir.iterdir() if p.stem == tp.stem and p.suffix.lower() in {".mov", ".mp4", ".mkv", ".m4v"}), None)
        if video is None:
            print(f"no source video for {tp.name}, skipping")
            continue
        words = [w for w in d["words"] if w.get("type") == "word"]
        for w in words:
            w.setdefault("asr_start", w["start"])
            w.setdefault("asr_end", w["end"])
        n = align(words, torch.from_numpy(speech_audio(video)).unsqueeze(0), model, tokenizer, aligner)
        # rebuild spacing entries from refined times so pack sees the real gaps
        out, prev = [], None
        for w in words:
            if prev is not None and w["start"] > prev["end"]:
                out.append({"text": " ", "start": prev["end"], "end": w["start"], "type": "spacing", "speaker_id": w.get("speaker_id")})
            out.append(w)
            prev = w
        d["words"], d["aligned"] = out, True
        tp.write_text(json.dumps(d, indent=1))
        moved = np.median([abs(w["start"] - w["asr_start"]) for w in words]) if words else 0
        print(f"aligned: {tp.name}  {n}/{len(words)} words  median start shift {moved * 1000:.0f}ms")


if __name__ == "__main__":
    main()
