"""Do the scores predict anything? Sets each published video's scores beside what it really did.

  ratchet results            reads results.csv at the workspace root

results.csv has a row per video and platform: video (folder name without the date), platform, views, and optionally
followers, likes, comments, shares, saves, and curve, the retention graph as "second:percent" pairs ("0:100 3:63 70:6").

Platforms differ far more than videos do, so every number is first divided by that platform's own median, then averaged
over the platforms. The match between a score and a result is a rank correlation (1 = same order, 0 = none, -1 = reversed)
with the odds of seeing one at least that strong by luck. Believe it under 5%, and only then.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import statistics
from collections import defaultdict
from itertools import permutations
from pathlib import Path

from .library import videos
from .paths import WORKSPACE

HOLD_S = 3
Row = dict[str, str]


def curve(text: str) -> list[tuple[float, float]]:
    return sorted((float(s), float(p)) for s, p in (pair.split(":") for pair in text.split()))


def hold(row: Row) -> float | None:
    """Percent of the starting viewers still watching at HOLD_S (the first point 2-5 s in)."""
    points = curve(row.get("curve") or "")
    near = [p for s, p in points if HOLD_S - 1 <= s <= HOLD_S + 2]
    return 100 * near[0] / points[0][1] if near and points[0][1] else None


def halfway(row: Row) -> float | None:
    """Percent of the viewers who got past the hook still watching around the middle (the point nearest it, within a tenth
    of the length). The body of the story decides this one, not the opening."""
    points, held = curve(row.get("curve") or ""), hold(row)
    if not held:
        return None
    end = points[-1][0]
    at, left = min(points, key=lambda p: abs(p[0] - end / 2))
    return 100 * (100 * left / points[0][1]) / held if abs(at - end / 2) <= end / 10 else None


def views(row: Row) -> float | None:
    return float(row["views"]) if row.get("views") else None


def against_platform(rows: list[Row], value) -> dict[str, float]:
    """video -> its value as a multiple of the platform's median, averaged (geometric) over its platforms.
    A platform with fewer than 3 videos has no useful median and is left out."""
    by_platform: dict[str, dict[str, float]] = defaultdict(dict)
    for row in rows:
        if v := value(row):
            by_platform[row["platform"]][row["video"]] = v
    logs: dict[str, list[float]] = defaultdict(list)
    for values in by_platform.values():
        if len(values) >= 3:
            middle = statistics.median(values.values())
            for name, v in values.items():
                logs[name].append(math.log(v / middle))
    return {name: math.exp(statistics.fmean(x)) for name, x in logs.items()}


OUTCOMES = {"stayed past 3s": hold, "then to halfway": halfway, "views": views}


def ranks(values: list[float]) -> list[float]:
    return [sum(v < x for v in values) + (sum(v == x for v in values) - 1) / 2 for x in values]


def match(a: list[float], b: list[float]) -> tuple[float, float] | None:
    """(rank correlation, odds of one at least that strong by luck). None when there is nothing to compare."""
    if len(a) < 4 or len(set(a)) < 2 or len(set(b)) < 2:
        return None
    ra, rb = ranks(a), ranks(b)
    rho = statistics.correlation(ra, rb)
    if len(a) <= 7:
        shuffles = list(permutations(rb))
    else:
        rng = random.Random(1)
        shuffles = [rng.sample(rb, len(rb)) for _ in range(5000)]
    return rho, sum(abs(statistics.correlation(ra, s)) >= abs(rho) - 1e-9 for s in shuffles) / len(shuffles)


def last_score(edit: Path, script: bool = False) -> dict | None:
    """The latest score of a finished cut, else of the script. script: of the script only."""
    path = edit / "story_scores.jsonl"
    rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    if script:
        return next((r for r in reversed(rows) if r.get("of", "script") == "script"), None)
    return next((r for r in reversed(rows) if r.get("of", "script") != "script"), rows[-1] if rows else None)


def signals(last: dict) -> dict[str, float]:
    """Everything a score says about a video, by name."""
    judged = {"hook": last.get("hook"), "story": last["score"], **last.get("parts", {}), **last.get("measured", {})}
    return {k: v for k, v in judged.items() if v is not None}


def scores(root: Path) -> dict[str, dict[str, float]]:
    """video -> its latest scores."""
    found = {v.name: last_score(v.edit) for v in videos(root).values()}
    return {name: signals(last) for name, last in found.items() if last}


def table(rows: list[Row], judged: dict[str, dict[str, float]]) -> str:
    outcomes = {name: against_platform(rows, value) for name, value in OUTCOMES.items()}
    videos = sorted(outcomes["views"], key=lambda v: -outcomes["views"][v])
    out = ["Each result is a multiple of your usual on the same platform (1.0 = your median).", "",
           f"{'video':22s} {'hook':>5s} {'story':>6s} {'past 3s':>8s} {'halfway':>8s} {'views':>7s}"]
    for v in videos:
        s = judged.get(v, {})
        cells = [f"{x:.1f}x" if (x := outcomes[o].get(v)) else "-" for o in OUTCOMES]
        out.append(f"{v:22s} {s.get('hook', '-'):>5} {s.get('story', '-'):>6} {cells[0]:>8s} {cells[1]:>8s} {cells[2]:>7s}")
    signals = {name: {v: s[name] for v, s in judged.items() if name in s} for name in dict.fromkeys(k for s in judged.values() for k in s)}
    signals |= {name: outcomes[name] for name in OUTCOMES if name != "views"}
    out += ["", f"{'does it track...':28s}" + "".join(f" {o:>20s}" for o in OUTCOMES)]
    tried = 0
    for name, values in signals.items():
        cells = []
        for what, result in outcomes.items():
            both = [v for v in values if v in result]
            m = match([values[v] for v in both], [result[v] for v in both]) if what != name else None
            tried += bool(m)
            cells.append(f"{m[0]:+.2f} ({m[1]:.0%} luck, {len(both)})" if m else "-")
        out.append(f"{name:28s}" + "".join(f" {c:>20s}" for c in cells))
    out += ["", f"{tried} matches tried: about {tried / 20:.0f} would fall under 5% by luck alone. "
            f"{len(videos)} videos can only show a very strong link; "
            "about 20 are needed for an ordinary one."]
    return "\n".join(out)


def main() -> None:
    argparse.ArgumentParser(prog="ratchet results", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    path = WORKSPACE / "results.csv"
    if not path.exists():
        raise SystemExit(f"no {path}: see ratchet results --help for what goes in results.csv")
    with path.open() as f:
        print(table(list(csv.DictReader(f)), scores(WORKSPACE)))


if __name__ == "__main__":
    main()
