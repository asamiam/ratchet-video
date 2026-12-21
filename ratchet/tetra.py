"""Optional: published numbers from your own Tetra goals -> results.csv, for `ratchet results` and the dashboard.

Install tetra-cli and sign in (`tetra-cli auth login --stdin`); it keeps the key, ratchet never sees it. Then in ratchet.toml:

    [tetra]
    views = "Social Media > Audience"           # one entry per video and platform: views, likes, comments ...
    retention = "Social Media > Retention"      # optional: the "still watching" graph of each
    command = "tetra-cli"                       # optional: how to run it, e.g. from another environment

    ratchet tetra          read them now (this only reads)

An entry's first tag is its platform. It belongs to the video published that day; two on one day are told apart by length.
"""
from __future__ import annotations

import argparse
import csv
import json
import shlex
import shutil
import subprocess
from pathlib import Path

from .library import Video, videos
from .media import probe_duration
from .paths import CONFIG, WORKSPACE

COLUMNS = {"followers": ("followers",), "views": ("views",), "likes": ("likes", "engagement"), "comments": ("comments",),
           "shares": ("shares",), "saves": ("saves", "bookmarks")}     # results.csv column <- names an entry may use


def command() -> list[str]:
    return shlex.split(CONFIG.get("tetra", {}).get("command", "tetra-cli"))


def connected() -> bool:
    return bool(CONFIG.get("tetra", {}).get("views")) and shutil.which(command()[0]) is not None


def entries(goal: str) -> list[dict]:
    ran = subprocess.run([*command(), "events", "list", "--goal", goal, "--limit", "1000"], capture_output=True, text=True)
    if ran.returncode:
        raise SystemExit(f"tetra-cli could not read {goal!r}: {(ran.stderr or ran.stdout).strip()[-300:]}")
    return json.loads(ran.stdout)["events"]


def posted_on(day: str, length: float, published: list[Video], seconds=probe_duration) -> str | None:
    same = [v for v in published if v.posted == day]
    if len(same) < 2 or not length:
        return same[0].name if same else None
    return min(same, key=lambda v: min((abs(seconds(f) - length) for f in v.published), default=1e9)).name


def rows(grow: list[dict], retention: list[dict], published: list[Video], seconds=probe_duration) -> tuple[list[dict], list[str]]:
    """(results.csv rows, entries that match no published video)."""
    found: dict[tuple[str, str], dict] = {}
    skipped = []
    for kind, events in (("views", grow), ("curve", retention)):
        for e in events:
            points = e.get("outcome") or []
            if not points:
                continue
            length = points[0].get("length") if kind == "views" else points[-1]["second"]
            video = posted_on(e["day"], length or 0, published, seconds)
            if not video:
                skipped.append(f"{e['day']} {e.get('title') or ''}".strip())
                continue
            platform = e["tags"][0]["name"] if e.get("tags") else "untagged"
            row = found.setdefault((video, platform), {"video": video, "platform": platform, "posted": e["day"]})
            if kind == "views":
                row |= {ours: next((points[0][t] for t in theirs if points[0].get(t) is not None), None) for ours, theirs in COLUMNS.items()}
            else:
                row["curve"] = " ".join(f"{p['second']:g}:{p['watching']:g}" for p in points)
    return sorted(found.values(), key=lambda r: (r["posted"], r["video"], r["platform"])), skipped


def pull(root: Path = WORKSPACE) -> str:
    goals = CONFIG.get("tetra", {})
    if not goals.get("views"):
        raise SystemExit("no [tetra] views goal in ratchet.toml: see ratchet tetra --help")
    published = [v for v in videos(root).values() if v.posted]
    found, skipped = rows(entries(goals["views"]), entries(goals["retention"]) if goals.get("retention") else [], published)
    if not found:
        raise SystemExit("no entry matches a published video; results.csv is unchanged")
    path = root / "results.csv"
    with path.with_suffix(".tmp").open("w", newline="") as f:
        out = csv.DictWriter(f, ["video", "platform", "posted", *COLUMNS, "curve"])
        out.writeheader()
        out.writerows(found)
    path.with_suffix(".tmp").replace(path)
    note = "".join(f"\n  no published video for {s}: skipped" for s in skipped)
    return f"{len(found)} rows, {len({r['video'] for r in found})} videos -> {path}{note}"


def main() -> None:
    argparse.ArgumentParser(prog="ratchet tetra", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter).parse_args()
    print(pull())


if __name__ == "__main__":
    main()
