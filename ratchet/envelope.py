"""10ms loudness envelope of a source's audio, for snapping cut edges and caption timings to real speech.

Whisper's word edges drift (starts run early after pauses, ends early before them), and fixed pads can
run into the next word. The envelope is ground truth: cached as <edit>/ae/<stem>.env.npy (dBFS per 10ms).
"""
from __future__ import annotations

from pathlib import Path

import numpy as np

from .media import speech_audio

HOP = 0.01  # seconds per envelope frame
SR = 16000


def envelope(video: Path, cache_dir: Path) -> np.ndarray:
    out = cache_dir / f"{video.stem}.env.npy"
    if out.exists():
        return np.load(out)
    x = speech_audio(video)
    n = int(SR * HOP)
    frames = x[: len(x) // n * n].reshape(-1, n)
    db = 10 * np.log10((frames ** 2).mean(axis=1) + 1e-10)
    cache_dir.mkdir(parents=True, exist_ok=True)
    np.save(out, db)
    return db


def speech_threshold(db: np.ndarray) -> float:
    """Speech level (75th pct) - 18 dB, never below floor + 12 dB. Gated recordings (OBS noise gate)
    have a -100 dB floor, so floor-relative thresholds alone call breaths and room tone speech."""
    return float(max(np.percentile(db, 10) + 12, np.percentile(db, 75) - 18))


def _idx(t: float, db: np.ndarray) -> int:
    return int(np.clip(round(t / HOP), 0, len(db) - 1))


def is_speech(db: np.ndarray, t: float, thr: float) -> bool:
    i = _idx(t, db)
    return bool(db[max(0, i - 2): i + 3].mean() > thr)  # 50ms smoothing


def onset(db: np.ndarray, a: float, b: float, thr: float) -> float | None:
    """First time in [a, b] where speech starts, else None."""
    i, j = _idx(a, db), _idx(b, db)
    hit = np.nonzero(db[i:j + 1] > thr)[0]
    return (i + int(hit[0])) * HOP if len(hit) else None


def offset(db: np.ndarray, a: float, b: float, thr: float) -> float | None:
    """Last time in [a, b] where speech is still on, else None."""
    i, j = _idx(a, db), _idx(b, db)
    hit = np.nonzero(db[i:j + 1] > thr)[0]
    return (i + int(hit[-1]) + 1) * HOP if len(hit) else None
