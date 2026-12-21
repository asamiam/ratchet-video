"""Is it working? Whatever you make videos for, counted per day: sales, subscribers, signups, visits.

Every source gives the same thing, a line per day: "2026-12-01, 14". To see where a number comes from, give a line per
day and origin instead: "2026-12-01, 9, tiktok.com". Three ways to provide it:
  - type or paste it on the dashboard (kept in measures/<Name>.csv in the workspace)
  - a CSV file:              ratchet.toml   [measures]   Sales = "exports/sales.csv"
  - a command that prints it: ratchet.toml   [measures]   Visits = "python visits.py"
A command runs in the workspace when you refresh, with your own logins; its last output is kept in .ratchet/measures/.
Commands are only ever read from ratchet.toml, never taken from the page.
"""
from __future__ import annotations

import csv
import datetime
import re
import shlex
import subprocess
from pathlib import Path

from .paths import CONFIG, WORKSPACE

TIMEOUT_S = 300


def _is_number(text: str) -> bool:
    try:
        float(text)
    except ValueError:
        return False
    return True


def rows(text: str) -> list[tuple[str, float, str]]:
    """[(day, number, origin or "")]. The first line may be a heading. A third column that is a number is another
    count, not an origin, and is ignored like every column after it."""
    out = []
    for n, row in enumerate(csv.reader(text.strip().splitlines(), skipinitialspace=True), 1):
        if not any(c.strip() for c in row):
            continue
        try:
            day, count = datetime.date.fromisoformat(row[0].strip()).isoformat(), float(row[1])
            if not 0 <= count < float("inf"):
                raise ValueError
        except (ValueError, IndexError):
            if n == 1 and not re.match(r"\s*\d", row[0]):
                continue
            raise ValueError(f"line {n}: need a date and a number, like 2026-12-01, 14") from None
        origin = row[2].strip() if len(row) > 2 else ""
        out.append((day, count, "" if _is_number(origin) else origin))
    return out


def parse(text: str) -> dict[str, float]:
    """day -> number; a repeated day adds up."""
    days: dict[str, float] = {}
    for day, count, _ in rows(text):
        days[day] = days.get(day, 0) + count
    return days


def origins(text: str) -> dict[str, dict[str, float]]:
    """origin -> day -> number, for the lines that name one."""
    out: dict[str, dict[str, float]] = {}
    for day, count, origin in rows(text):
        if origin:
            days = out.setdefault(origin, {})
            days[day] = days.get(day, 0) + count
    return out


def _file(name: str) -> str:
    if not re.fullmatch(r"[\w][\w ()&'%-]{0,59}", name) or name != name.strip():
        raise ValueError("a name is letters, numbers and spaces, 60 at most")
    return f"{name}.csv"


def is_file(source: str) -> bool:
    return source.lower().endswith(".csv") and len(shlex.split(source)) == 1


def add(name: str, text: str, root: Path = WORKSPACE) -> None:
    """Numbers typed on the page. Adding to a name that exists updates the days given and keeps the others."""
    if name in CONFIG.get("measures", {}):
        raise ValueError(f"{name} already comes from ratchet.toml")
    new, path = rows(text), root / "measures" / _file(name)
    if not new:
        raise ValueError("add at least one day")
    path.parent.mkdir(exist_ok=True)
    given = {day for day, _, _ in new}
    kept = [r for r in (rows(path.read_text()) if path.exists() else []) if r[0] not in given]
    with path.open("w", newline="") as f:
        csv.writer(f, lineterminator="\n").writerows((d, f"{n:.15g}", *([o] if o else [])) for d, n, o in sorted(kept + new))


def refresh(root: Path = WORKSPACE, config: dict | None = None) -> list[str]:
    """Run every command -> what went wrong. A command that fails, or prints something else, keeps its last good numbers."""
    problems = []
    for name, source in (CONFIG if config is None else config).get("measures", {}).items():
        if is_file(source):
            continue
        try:
            out = root / ".ratchet" / "measures" / _file(name)
            ran = subprocess.run(shlex.split(source), cwd=root, capture_output=True, text=True, timeout=TIMEOUT_S)
            if ran.returncode:
                raise ValueError(ran.stderr.strip().splitlines()[-1] if ran.stderr.strip() else f"stopped with code {ran.returncode}")
            if not parse(ran.stdout):
                raise ValueError("it printed no days: each line needs a date and a number")
        except (OSError, ValueError, subprocess.TimeoutExpired) as e:
            problems.append(f"{name}: {e}")
            continue
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(ran.stdout)
    return problems


def read(root: Path = WORKSPACE, config: dict | None = None) -> list[dict]:
    """[{name, from, days, origins, first, last, problem}] with first..last the days the numbers cover: a day missing inside is 0.
    A command counts up to the day it ran; a file or typed numbers up to their last line."""
    out = []
    sources = dict((CONFIG if config is None else config).get("measures", {}))
    typed = {p.stem: p for p in sorted((root / "measures").glob("*.csv")) if p.stem not in sources}
    for name, source in [*sources.items(), *((n, None) for n in typed)]:
        command = source is not None and not is_file(source)
        path = typed[name] if source is None else root / ".ratchet" / "measures" / f"{name}.csv" if command else root / source
        row = {"name": name, "from": "numbers you typed" if source is None else "your command" if command else source,
               "days": {}, "origins": {}, "first": None, "last": None, "problem": None}
        try:
            text = path.read_text()
            row["days"], row["origins"] = parse(text), origins(text)
        except FileNotFoundError:
            row["problem"] = "No numbers yet. Refresh to run its command." if command else f"There is no {source}."
        except ValueError as e:
            row["problem"] = f"{path.name}, {e}"
        if row["days"]:
            row["first"], row["last"] = min(row["days"]), max(row["days"])
            if command:
                row["last"] = max(row["last"], datetime.date.fromtimestamp(path.stat().st_mtime).isoformat())
        out.append(row)
    return out
