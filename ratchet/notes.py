"""Notes and script messages sent from the dashboard: the user presses Send, whoever is editing gets them.

  ratchet notes            print what was sent since last time, then forget it
  ratchet notes --wait     the same, but wait until something is sent (run it in the background: it ends when notes arrive)
  ratchet notes --reply "<video>" "<text>"     answer in the chat under that video's script

The notes themselves stay in edit/page_<ver>.json (ratchet.changes); this is only the "they're ready" signal.
The chat is in edit/script_chat.jsonl (ratchet.script).
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import library, script
from .paths import CACHE

EVERY_S = 1
INBOX, LISTENER = "notes_sent.json", "notes_listener"      # in .ratchet/


def write_up(name: str, ver: str, page: Path, lines: list[dict], order: list[str], edits: dict) -> str:
    """What was sent, as text: every note with the clip number the user sees, its words and its time in the last render."""
    notes, known = edits.get("notes", {}), {line["name"]: line for line in lines}
    out = [f"Notes on {name} ({ver}), saved in {page}"]
    if notes.get(""):
        out.append(f"- whole video: {notes['']}")
    for key in [*order, *(k for k in notes if k and k not in order)]:
        if not notes.get(key):
            continue
        line = known.get(key, {})
        where = f"clip {order.index(key) + 1}" if key in order else "left out" if line else "no longer there"
        at = f", {line['out']:.1f}-{line['out'] + line['len']:.1f}s" if line.get("out") is not None else ""
        said = " ".join(w[0] for w in line.get("words", []))
        out.append(f"- {where} [{key}{at}] \"{said}\": {notes[key]}")
        out += [f"    on screen there, in visuals.json: {json.dumps(v, ensure_ascii=False)}" for v in line.get("visuals", [])]
    changed = [f"{what}: {', '.join(edits[k])}" for k, what in (("removed", "removed"), ("reused", "reused")) if edits.get(k)]
    if edits.get("order"):
        changed.append(f"order: {', '.join(order)}")
    return "\n".join([*out, *(["Edited on the page: " + "; ".join(changed)] if changed else [])])


def listening(folder: Path = CACHE) -> bool:
    try:
        return time.time() - (folder / LISTENER).stat().st_mtime < 5 * EVERY_S
    except FileNotFoundError:
        return False


def send(key: str, text: str, folder: Path = CACHE) -> None:
    """Sending the same video again before anyone read it replaces what was waiting."""
    folder.mkdir(parents=True, exist_ok=True)
    box, tmp = folder / INBOX, folder / f"{INBOX}.tmp"
    waiting = json.loads(box.read_text()) if box.exists() else {}
    tmp.write_text(json.dumps({**waiting, key: text}, ensure_ascii=False))
    tmp.replace(box)


def waiting(key: str, folder: Path = CACHE) -> bool:
    """Sent, and not read yet."""
    try:
        return key in json.loads((folder / INBOX).read_text())
    except FileNotFoundError:
        return False


def take(folder: Path = CACHE) -> str:
    """Everything waiting, once."""
    box, mine = folder / INBOX, folder / f"{INBOX}.read"
    try:
        box.replace(mine)
    except FileNotFoundError:
        return ""
    return "\n\n".join(json.loads(mine.read_text()).values())


def main() -> None:
    ap = argparse.ArgumentParser(prog="ratchet notes", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--wait", action="store_true", help="wait until notes are sent")
    ap.add_argument("--reply", nargs=2, metavar=("VIDEO", "TEXT"), help="answer in the chat under a video's script")
    a = ap.parse_args()
    if a.reply:
        edit = library.edit_of(a.reply[0])
        if edit is None:
            sys.exit(f"no video called {a.reply[0]!r}")
        script.say(edit, "claude", a.reply[1])
        return
    CACHE.mkdir(parents=True, exist_ok=True)
    try:
        while not (text := take()) and a.wait:
            (CACHE / LISTENER).touch()
            time.sleep(EVERY_S)
    except KeyboardInterrupt:
        sys.exit(1)
    finally:
        (CACHE / LISTENER).unlink(missing_ok=True)
    print(text or "no notes waiting")


if __name__ == "__main__":
    main()
