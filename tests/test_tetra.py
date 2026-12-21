"""Tetra entries -> results.csv rows, without a Tetra."""
from pathlib import Path

from ratchet.library import Video
from ratchet.tetra import rows

SHORT, LONG = (Video(n, "2026-01-01", posted="2026-01-02", published=[Path(n)]) for n in ("Short", "Long"))
LENGTH = {"Short": 30.0, "Long": 90.0}


def entry(day, platform, *points):
    return {"day": day, "title": "t", "tags": [{"name": platform}], "outcome": list(points)}


def test_two_videos_on_one_day_are_told_apart_by_length_and_both_goals_meet_in_one_row():
    grow = [entry("2026-01-02", "TikTok", {"views": 10, "engagement": 3, "length": 88}),
            entry("2026-01-02", "X", {"views": 5, "likes": 1, "length": 31}),
            entry("2026-02-02", "X", {"views": 9})]
    kept = [entry("2026-01-02", "TikTok", {"second": 0, "watching": 100}, {"second": 90, "watching": 5})]
    found, skipped = rows(grow, kept, [SHORT, LONG], lambda f: LENGTH[f.name])
    assert [(r["video"], r["platform"], r["views"], r["likes"]) for r in found] == [("Long", "TikTok", 10, 3), ("Short", "X", 5, 1)]
    assert found[0]["curve"] == "0:100 90:5" and skipped == ["2026-02-02 t"]
