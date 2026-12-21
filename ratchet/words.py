"""Transcript words ({text, start, end, type, ...}): the one place that decides which of them a time range holds."""
from __future__ import annotations


def spoken_in(words: list[dict], start: float, end: float) -> list[dict]:
    """Spoken words overlapping start..end (spacing and audio events left out)."""
    return [w for w in timed_in(words, start, end) if w.get("type", "word") == "word"]


def timed_in(words: list[dict], start: float, end: float) -> list[dict]:
    """Every timed entry overlapping start..end, spacing included."""
    return [w for w in words if w.get("start") is not None and w.get("end") is not None
            and w["end"] > start and w["start"] < end]
