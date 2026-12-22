"""How good is a script? A 0-100 score and a level on the story ladder (guides/storytelling.md).

A judge (Claude, or a local model) marks where the script hooks, raises stakes, builds and releases tension, opens and
closes loops: always by quoting it word for word, never by giving a number. This module checks each quote is really in
the script, works out when it is said, and does the arithmetic. Same marks, same score.

  ratchet score "<folder>"                          score script.md with the marks in edit/story.json
  ratchet score "<folder>" --judge qwen3.8:27b      have a local Ollama model write the marks first
  ratchet score "<folder>" --cut mobile             score the finished cut instead: its words, at their real times

The hook gets its own 0-100 (ratchet.hook), and the pace is measured, not judged. Neither is a promise of views:
`ratchet results` checks the scores against what the published videos really did.

Five rungs, 20 points each. A rung is reached at 12 (solid marks throughout), the signature at 16 (it has to be
unmistakable), and a level needs every rung below it. Each score is kept in
edit/story_scores.jsonl, so the next one shows the change. Compare scores by the same judge only, and read
a change under 5 points as noise: a model marks the same script slightly differently each time.

A spot after the opening where a stranger can't tell what is meant costs LOST points, and marks on its sentence earn nothing.
"""
from __future__ import annotations

import argparse
import collections
import datetime
import hashlib
import json
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from . import hook
from .paths import SKILL, THEME
from .script import spoken
from .timeline import edl_rate, said

LEVELS = ("Not a story yet", "Reporter", "Magician", "Fortune Teller", "Architect", "Maestro")
RUNGS = ("Facts", "Hooks", "Stakes", "Arcs and loops", "Signature")
PAIRED = ("hooks", "arcs", "loops")     # marks that go from one line to another
KINDS = ("facts", "hooks", "stakes", "arcs", "loops", "signature")
REACHED = (12, 12, 12, 12, 16)          # of a rung's 20 points
LOST = 5                                # a first guess, per confusing spot
WORDS_PER_S = 2.6                       # measured on published talking-head cuts
JOINERS = {"so", "then", "and", "but", "now", "because", "plus", "also", "well"}
INTRO_S, EARLY_S, LOOP_S, DEAD_S = 10, 5, 8, 15


# -------- the script ---------------------------------------------------------


def paced(script: str) -> list[tuple[float, str]]:
    """A script's words at speaking pace: (seconds, word)."""
    out, n = [], 0
    for word in script.split():
        out.append((n / WORDS_PER_S, word))
        n += len(tokens(word))
    return out


def in_cut(edit: Path, version: str) -> tuple[list[tuple[float, str]], dict]:
    """The words of a finished cut at their output times, and its edit list."""
    path = edit / f"edl_{version}.json"
    if not path.exists():
        raise SystemExit(f"no {path}; have {', '.join(sorted(p.stem.removeprefix('edl_') for p in edit.glob('edl_*.json'))) or 'none'}")
    edl = json.loads(path.read_text())
    return said(edl, edit, edl_rate(edl, edit)), edl


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9']+", text.lower().replace("’", "'"))


def find(words: list[str], quote: str, after: int = 0) -> tuple[int, int] | None:
    """(first word, one past the last) of quote in words, from `after` on."""
    want = tokens(quote)
    starts = range(after, len(words) - len(want) + 1) if want else ()
    return next(((i, i + len(want)) for i in starts if words[i:i + len(want)] == want), None)


# -------- the marks ----------------------------------------------------------


@dataclass(frozen=True)
class Mark:
    """A quote the script really contains. Times are seconds into the video, at speaking pace."""
    quote: str
    share: float                 # 1/3 weak, 2/3 solid, 1 strong
    start: float
    end: float
    lands: float | None = None   # start of the line it snaps to, releases on or pays off with


def check_shape(marks: dict, kinds: tuple[str, ...] = KINDS) -> None:
    for kind in kinds:
        for m in marks.get(kind, []):
            if not isinstance(m, dict) or not isinstance(m.get("quote"), str) or m.get("strength") not in (1, 2, 3):
                raise SystemExit(f'{kind}: each mark needs a "quote" and a "strength" of 1, 2 or 3, got {m}')


def locate(words: list[tuple[float, str]], marks: dict, muddy: set[int] = frozenset()) -> tuple[dict[str, list[Mark]], list[str]]:
    """Marks placed on the video's clock, and what is wrong with the ones that can't be. muddy: the words of confusing sentences."""
    check_shape(marks)
    clocked = [(t, token) for t, word in words for token in tokens(word)]
    times, words = [t for t, _ in clocked], [token for _, token in clocked]
    placed: dict[str, list[Mark]] = {k: [] for k in KINDS}
    problems = []
    for kind in KINDS:
        for m in marks.get(kind, []):
            at = find(words, m["quote"])
            to = find(words, m.get("to") or "", at[1]) if at and kind in PAIRED else None
            if not at:
                problems.append(f'{kind}: not in the script: "{m["quote"]}"')
            elif kind in PAIRED and not to:
                why = f'"{m["to"]}" does not come after' if m.get("to") else "never paid off:"
                problems.append(f'{kind}: {why} "{m["quote"]}"')
            elif muddy & {*range(*at), *range(*(to or (0, 0)))}:
                problems.append(f'{kind}: a stranger is lost at "{m["quote"]}"')
            else:
                lands = times[to[0]] if to else None
                placed[kind].append(Mark(m["quote"], m["strength"] / 3, times[at[0]], times[at[1] - 1] + 1 / WORDS_PER_S, lands))
    return placed, problems


def confusing(words: list[tuple[float, str]], marks: dict) -> tuple[list[str], set[int], list[str]]:
    """Spots after the opening that lose a stranger (the opening's own are the hook's to count), the words of their
    sentences, and what is wrong with the marks that can't be placed."""
    check_shape(marks, ("lost",))
    heard, line, n = [], [], 0
    for _, word in words:
        heard += (its := tokens(word))
        line += [n] * len(its)
        n += word.endswith((".", "?", "!"))
    first = len(tokens(hook.opening(words)))
    spots, muddy, problems = {}, set(), []
    for m in marks.get("lost", []):
        if m["strength"] != 1:
            raise SystemExit("lost: the strength is always 1, a confusing spot is never a good line")
        if at := find(heard, m["quote"], first):
            spots[at] = m["quote"]
            muddy |= set(line[slice(*at)])
        elif not find(heard, m["quote"]):
            problems.append(f'lost: not in the script: "{m["quote"]}"')
    return list(spots.values()), {i for i, at in enumerate(line) if at in muddy}, problems


# -------- the score ----------------------------------------------------------


@dataclass(frozen=True)
class Part:
    """One thing a rung asks for."""
    rung: int
    points: float
    most: float
    fix: str


@dataclass(frozen=True)
class Result:
    parts: list[Part]
    dead: list[tuple[float, float]]
    problems: list[str]
    turns: list[float]            # when a loop opens or closes, or a hook or arc lands
    lost: list[str] | None = None    # confusing spots; None: marked before clarity counted

    def rung(self, n: int) -> float:
        return sum(p.points for p in self.parts if p.rung == n)

    @property
    def total(self) -> int:
        return max(0, round(sum(p.points for p in self.parts)) - LOST * len(self.lost or []))

    @property
    def level(self) -> int:
        return next((n for n in range(5) if self.rung(n) < REACHED[n] - 1e-9), 5)

    @property
    def name(self) -> str:
        return LEVELS[self.level]

    def next_steps(self) -> list[str]:
        """What to fix: the rung that blocks the next level first, then wherever the most points are left."""
        todo = sorted((p for p in self.parts if p.points < p.most - 1e-9),
                      key=lambda p: (p.rung != self.level, p.points - p.most))
        return ([f'Clarity (+{LOST}): say what they need to know before "{q}"' for q in self.lost or []]
                + [f"{RUNGS[p.rung]} (+{p.most - p.points:.0f}): {p.fix}" for p in todo])


def best(marks: list[Mark], n: int = 1) -> float:
    """Average share of the n strongest marks; missing ones count as nothing."""
    unique = {m.start: m for m in sorted(marks, key=lambda m: m.share)}.values()
    return sum(sorted((m.share for m in unique), reverse=True)[:n]) / n


def dead_stretches(placed: dict[str, list[Mark]], length: float) -> list[tuple[float, float]]:
    """Runs of more than DEAD_S where nothing opens, turns or pays off."""
    events = {0.0, length}
    for kind in ("hooks", "stakes", "arcs", "loops"):
        events |= {t for m in placed[kind] for t in (m.start, m.lands) if t is not None}
    ordered = sorted(events)
    return [(a, b) for a, b in zip(ordered, ordered[1:], strict=False) if b - a > DEAD_S]


def score(script: str | list[tuple[float, str]], marks: dict) -> Result:
    """script: its text, or (seconds, word) pairs when the real times are known."""
    words = paced(script) if isinstance(script, str) else script
    lost, muddy, unplaced = confusing(words, marks)
    placed, problems = locate(words, marks, muddy)
    problems += unplaced
    intro = [m for m in placed["hooks"] if m.start <= INTRO_S]
    body = [m for m in placed["hooks"] if m.start > INTRO_S]
    early = [m for m in placed["stakes"] if m.start <= EARLY_S]
    loops = [m for m in placed["loops"] if m.lands - m.end >= LOOP_S]
    dead = dead_stretches(placed, words[-1][0] + 1 / WORDS_PER_S if words else 0.0)
    where = ", ".join(f"{clock(a)}-{clock(b)}" for a, b in dead)
    return Result([
        Part(0, 20 * best(placed["facts"], 3), 20, "give three concrete facts: a number, a name, a thing that happened"),
        Part(1, 10 * best(intro), 10, f"in the first {INTRO_S}s, lean the viewer one way and snap them back"),
        Part(1, 10 * best(body), 10, "turn the story again in the body: set up what they expect, then reverse it"),
        Part(2, 2 * best(early), 2, f"make it about the viewer in the first {EARLY_S}s already"),
        Part(2, 18 * best(placed["stakes"]), 18, "say what the viewer loses or gains: their problem, their desire, their use"),
        Part(3, 9 * best(loops), 9, f"open a question early and answer it at least {LOOP_S}s later"),
        Part(3, 9 * best(placed["arcs"], 2), 9, "build tension and release it, twice: a hard line, then the payoff or laugh"),
        Part(3, 0 if dead else 2, 2, f"nothing opens, turns or pays off at {where}: cut it or add a turn"),
        Part(4, 20 * best(placed["signature"], 2), 20, "add what makes it yours: a recurring line, format or ending (THEME.md)"),
    ], dead, problems, sorted({t for m in loops for t in (m.start, m.lands)} | {m.lands for m in placed["hooks"] + placed["arcs"]}),
        lost if "lost" in marks else None)


def score_hook(words: list[tuple[float, str]], marks: dict) -> dict[str, float]:
    start, line, n = [], [], 0                  # the opening's words, and the number of the sentence each is in
    for word in hook.opening(words).split():
        start += (its := tokens(word))
        line += [n] * len(its)
        n += word.endswith((".", "?", "!"))
    check_shape(marks, (*hook.ASKS, "lost"))
    if any(m["strength"] != 1 for m in marks.get("lost", [])):
        raise SystemExit("lost: the strength is always 1, a confusing spot is never a good line")
    return hook.points(marks, lambda quote: set(line[slice(*at)]) if (at := find(start, quote)) else set())


def breakdown(result: Result, hooked: dict[str, float] | None) -> dict[str, float]:
    """Every part of both scores by name, so `ratchet results` can check them one at a time."""
    parts = {f"hook: {a}": p for a, p in (hooked or {}).items()} | {f"story: {r.lower()}": result.rung(n) for n, r in enumerate(RUNGS)}
    if result.lost is not None:
        parts["story: clarity"] = -LOST * len(result.lost)
    return {k: round(v, 1) for k, v in parts.items()}


def measure(words: list[tuple[float, str]], result: Result, edl: dict | None = None) -> dict[str, float]:
    """Facts about the pace, with no opinion in them."""
    end = words[-1][0] + 1 / WORDS_PER_S
    out = {"seconds": end, "words a minute": 60 * len(words) / end,
           "seconds after the last payoff": end - result.turns[-1] if result.turns else end,
           "turns a minute": 60 * len(result.turns) / end}
    if edl:
        changes = {o["start_in_output"] for o in edl.get("overlays", [])}
        out["cuts and graphics a minute"] = 60 * (len(edl["ranges"]) - 1 + len(changes)) / end
    return {k: round(v, 1) for k, v in out.items()}


def flow(script: str) -> list[str]:
    """What makes it drone when read out: sentences that keep opening on the same joining word, or that are all one length.
    Advice only, no points: nothing has shown yet that it moves views."""
    spoken_lines = [tokens(s) for s in re.split(r"(?<=[.?!])\s+", script)]
    spoken_lines = [s for s in spoken_lines if s]
    # ponytail: joining words only. "I" opens many sentences in any first-person script and nobody hears it.
    opens = collections.Counter(s[0] for s in spoken_lines if s[0] in JOINERS)
    out = [f'{n} of {len(spoken_lines)} sentences start with "{w.capitalize()}": keep the few that carry the story, cut the word from the rest'
           for w, n in opens.most_common() if n >= 4 and n > len(spoken_lines) / 15]
    at = 0
    while at < len(spoken_lines):
        end = at + 1
        while end < len(spoken_lines) and max(sizes := [len(s) for s in spoken_lines[at:end + 1]]) - min(sizes) <= 2:
            end += 1
        if end - at >= 5:
            out.append(f'{end - at} sentences in a row are about the same length, '
                       f'from "{" ".join(spoken_lines[at][:6])}": make one much shorter or longer')
        at = end
    return out


# -------- a local judge ------------------------------------------------------


TEXT, STRENGTH = {"type": "string"}, {"type": "integer", "enum": [1, 2, 3]}
SINGLE = {"type": "object", "properties": {"quote": TEXT, "strength": STRENGTH, "why": TEXT},
          "required": ["quote", "strength", "why"]}


def schema() -> dict:
    pair = {"type": "object", "properties": {"quote": TEXT, "to": {"type": ["string", "null"]}, "strength": STRENGTH, "why": TEXT},
            "required": ["quote", "to", "strength", "why"]}
    lost = hook.schema(SINGLE)["properties"]["lost"]
    return {"type": "object", "required": [*KINDS, "lost"],
            "properties": {**{k: {"type": "array", "items": pair if k in PAIRED else SINGLE} for k in KINDS}, "lost": lost}}


def prompt(script: str, voice: str) -> str:
    guide = (SKILL / "guides" / "storytelling.md").read_text()
    return (f"Mark this short-form video script against the story ladder. Answer with the marks as JSON.\n\n{guide}\n\n"
            f"# The creator's voice (rung 5 is judged against this)\n\n{voice or '(not written down yet)'}\n\n"
            f"# The script\n\n{script}\n")


def judge(words: list[tuple[float, str]], script: str, voice: str, model: str) -> dict:
    """Marks for the story and the hook. The hook is judged on the opening alone, as a scroller meets it."""
    return {**ask(model, prompt(script, voice), schema()), "hook": ask(model, hook.prompt(hook.opening(words)), hook.schema(SINGLE))}


def ask(model: str, question: str, shape: dict) -> dict:
    """JSON of this shape from a model on this machine's Ollama ($OLLAMA_HOST to point elsewhere)."""
    host = os.environ.get("OLLAMA_HOST") or "127.0.0.1:11434"
    body = {"model": model, "stream": False, "format": shape, "options": {"temperature": 0, "seed": 1, "num_ctx": 32768},
            "messages": [{"role": "user", "content": question}]}
    request = urllib.request.Request(f"{host if '://' in host else 'http://' + host}/api/chat", json.dumps(body).encode(),
                                     {"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=1800) as answer:
            return json.loads(json.load(answer)["message"]["content"])
    except urllib.error.URLError as e:
        raise SystemExit(f"no answer from {model} on Ollama at {host}: {e}") from e


# -------- report -------------------------------------------------------------


def clock(t: float) -> str:
    return f"{int(t) // 60}:{int(t) % 60:02d}"


def fingerprint(script: str) -> str:
    return hashlib.sha256(script.encode()).hexdigest()[:12]


def record(edit: Path, script: str, result: Result, judged_by: str, **more) -> dict | None:
    """Add this score to the history. Returns the one before it for the same thing (script or cut), None for the first."""
    path = edit / "story_scores.jsonl"
    of = more.setdefault("of", "script")
    rows = [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []
    rows = [r for r in rows if r.get("of", "script") == of]
    new = {"script": fingerprint(script), "score": result.total, "level": result.level,
           "judge": judged_by, **more}
    if rows and {k: rows[-1].get(k) for k in new} == new:
        return rows[-2] if len(rows) > 1 else None
    with path.open("a") as f:
        f.write(json.dumps({"at": datetime.datetime.now().isoformat(timespec="minutes"), **new}) + "\n")
    return rows[-1] if rows else None


def report(result: Result, before: dict | None, seconds: float, hooked: dict[str, float] | None = None,
           measured: dict[str, float] | None = None) -> str:
    was = f"  (was {before['score']}, {LEVELS[before['level']]}, judged by {before['judge']})" if before else ""
    out = []
    if hooked is not None:
        was_hook = f"  (was {before['hook']})" if before and before.get("hook") is not None else ""
        out += [f"Hook   {sum(hooked.values()):.0f}/100{was_hook}"]
        out += [f"  {a:6s} {'#' * round(p / 2.5):10s} {p:4.0f}/25  {'' if p > 24 else hook.ASKS[a]}".rstrip()
                for a, p in hooked.items() if a in hook.ASKS]
        if "clarity" in hooked:
            out += [f"  clarity {hooked['clarity']:.0f}  say what they need to know first, or cut it" if hooked["clarity"]
                    else "  clarity: nothing confusing"]
        out += [""]
    out += [f"Story  {result.total}/100  Level {result.level} of 5: {result.name}{was}", f"about {clock(seconds)} spoken", ""]
    for n, rung in enumerate(RUNGS):
        points = result.rung(n)
        out.append(f"  {n + 1} {rung:15s} {'#' * round(points / 2):10s} {points:4.0f}/20  {LEVELS[n + 1]}")
    if result.lost is not None:
        out.append(f"  clarity {-LOST * len(result.lost)}  a stranger is lost here" if result.lost else "  clarity: nothing confusing")
    if steps := result.next_steps():
        out += ["", f"To reach {LEVELS[result.level + 1]}:" if result.level < 5 else "To push it further:"]
        out += [f"  - {s}" for s in steps[:4]]
    if measured:
        out += ["", "Measured: " + ", ".join(f"{v:g} {k}" for k, v in measured.items())]
    if result.problems:
        out += ["", "Marks that did not count:", *(f"  - {p}" for p in result.problems)]
    return "\n".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(prog="ratchet score", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("folder", type=Path, help="the video folder, with script.md or a finished cut")
    ap.add_argument("--judge", metavar="MODEL", help="a local Ollama model that writes the marks")
    ap.add_argument("--cut", metavar="VERSION", help="score edit/edl_VERSION.json instead of script.md")
    a = ap.parse_args()
    edit, edl = a.folder / "edit", None
    if a.cut:
        words, edl = in_cut(edit, a.cut)
        script, marks_path = " ".join(w for _, w in words), edit / f"story_{a.cut}.json"
    else:
        path = a.folder / "script.md"
        if not path.exists():
            raise SystemExit(f"no {path}")
        script, marks_path = spoken(path.read_text()), edit / "story.json"
        words = paced(script)
    if not words:
        raise SystemExit("nothing is said in it: no words to score")
    if a.judge:
        voice = THEME / "THEME.md" if THEME else None
        marks = {"judge": a.judge, **judge(words, script, voice.read_text() if voice and voice.exists() else "", a.judge)}
        edit.mkdir(exist_ok=True)
        marks_path.write_text(json.dumps(marks, indent=1, ensure_ascii=False) + "\n")
    if not marks_path.exists():
        raise SystemExit(f"no {marks_path}: mark it first (guides/storytelling.md, guides/hook.md), or pass --judge <local model>")
    marks = json.loads(marks_path.read_text())
    result = score(words, marks)
    hooked = score_hook(words, marks["hook"]) if "hook" in marks else None
    measured = measure(words, result, edl)
    before = record(edit, script, result, marks.get("judge", "claude"), of=f"cut {a.cut}" if a.cut else "script",
                    hook=round(sum(hooked.values())) if hooked else None, measured=measured, parts=breakdown(result, hooked))
    print(report(result, before, words[-1][0], hooked, measured))
    print("\nFlow:", *(flow(script) or ["nothing repeats"]), sep="\n  - ")


if __name__ == "__main__":
    main()
