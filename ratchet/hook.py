"""How good is the opening? 0-100, from quotes a judge marks in it (guides/hook.md): 25 points for each thing it does,
less LOST for each spot where a stranger couldn't follow. A line that loses them earns nothing for its turn or its question.

Scored apart from the story because it decides something else: whether anyone is still there after three seconds.
"""
from __future__ import annotations

from .paths import SKILL

OPENING_S = 5
LOST = 15       # a first guess: compare "hook: clarity" with who stays past 3s in `ratchet results`
ASKS = {"topic": "say what it's about so a stranger gets it", "you": "name a problem or wish the viewer has",
        "turn": "go against what they expect", "wait": "leave one specific thing unanswered"}


def opening(said: list[tuple[float, str]]) -> str:
    """What is said up to the end of the sentence running at OPENING_S."""
    out: list[str] = []
    for t, word in said:
        if t >= OPENING_S and out and out[-1].endswith((".", "?", "!")):
            break
        out.append(word)
    return " ".join(out)


def points(marks: dict[str, list[dict]], lines) -> dict[str, float]:
    """Points per ask from its strongest real quote, and what confusing spots cost. lines(quote) gives the numbers of the
    opening's sentences it is in, none if it isn't there. Marks without "lost" are from before clarity counted: no clarity part."""
    lost = {m["quote"].lower().strip(): lines(m["quote"]) for m in marks.get("lost", [])}
    muddy = set().union(*lost.values())
    out = {ask: 25 * max((m["strength"] for m in marks.get(ask, []) if (at := lines(m["quote"])) and not (ask in ("turn", "wait") and at & muddy)),
                         default=0) / 3 for ask in ASKS}
    if "lost" in marks:
        out["clarity"] = -min(LOST * sum(bool(at) for at in lost.values()), sum(out.values())) or 0.0    # the hook never goes below 0
    return out


def schema(mark: dict) -> dict:
    lost = {**mark, "properties": {**mark["properties"], "strength": {"type": "integer", "enum": [1]}}}
    return {"type": "object", "required": [*ASKS, "lost"],
            "properties": {**{a: {"type": "array", "items": mark} for a in ASKS}, "lost": {"type": "array", "items": lost}}}


def prompt(text: str) -> str:
    return (f"Mark the opening of this short-form video. Answer with the marks as JSON.\n\n"
            f"{(SKILL / 'guides' / 'hook.md').read_text()}\n\n# The opening\n\n{text}\n")
