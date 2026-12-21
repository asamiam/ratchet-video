"""How good is the opening? 0-100, from quotes a judge marks in it (guides/hook.md): 25 points for each thing it does.

Scored apart from the story because it decides something else: whether anyone is still there after three seconds.
"""
from __future__ import annotations

from .paths import SKILL

OPENING_S = 5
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


def points(marks: dict[str, list[dict]], holds) -> dict[str, float]:
    """Points per ask from its strongest real quote. holds(quote) says whether the opening contains it."""
    return {ask: 25 * max((m["strength"] for m in marks.get(ask, []) if holds(m["quote"])), default=0) / 3 for ask in ASKS}


def schema(mark: dict) -> dict:
    return {"type": "object", "required": list(ASKS), "properties": {a: {"type": "array", "items": mark} for a in ASKS}}


def prompt(text: str) -> str:
    return (f"Mark the opening of this short-form video. Answer with the marks as JSON.\n\n"
            f"{(SKILL / 'guides' / 'hook.md').read_text()}\n\n# The opening\n\n{text}\n")
