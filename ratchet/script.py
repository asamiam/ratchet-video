"""The script of a video, and the conversation about it.

script.md is plain paragraphs. Each may start with who carries it and which section it is, in brackets:

  # Morning Routine

  [me, Hook] Everybody says to wake up at five. I tried it for a month.

  [video, Proof] (screen recording: the sleep chart)

The brackets are never read out, scored or copied. A paragraph wholly in (parentheses) is a direction, not speech.
Older scripts (WHO: "line", or headings with Say: lines) are read too. Beside it, in edit/:

  script_chat.jsonl     the dashboard's chat, one {"at", "who": "me"|"claude", "text"} per line
  script_notes.json     suggestions to highlight: [{"quote": "...", "say": "why", "better": "new words, or null"}]
  visuals.json          what is on screen: [{"quote": "...", "kind": "animation", "recording" or "clip", "show": "what we see"}]
  script_history/       what it said before each message to Claude, and before anything is replaced
"""
from __future__ import annotations

import datetime
import hashlib
import json
import re
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from pathlib import Path

WHO = ("me", "video")
KINDS = ("animation", "recording", "clip")
MARK = re.compile(r"\[(me|video)(?:,[ ]*([^\]\n]*))?\][ ]*", re.I)
NOTE = re.compile(r"(#|\*\*|- |---|Picture:|Clips?:|Clip times)")
HEADING = re.compile(r"##+\s+(.+)|\*\*([^*]+)\*\*$")
LABEL = re.compile(r"([A-Z][A-Z ]*):\s*")
DIRECTION = re.compile(r"\(.*\)")
WORD = re.compile(r"[a-z0-9'’]+", re.I)


@dataclass
class Part:
    who: str
    section: str
    text: str


def parse(markdown: str) -> list[Part]:
    """The paragraphs of the last version in the file, without headings and notes."""
    section, plain, say = "", [], []
    for line in map(str.strip, re.split(r"^# .*$", markdown, flags=re.M)[-1].splitlines()):
        if mark := MARK.match(line):
            plain.append(Part(mark[1].lower(), (mark[2] or "").strip(), line[mark.end():]))
        elif head := HEADING.fullmatch(line):
            section = re.sub(r"\s*\(.*", "", head[1] or head[2])
        elif line.startswith("Say:"):
            say.append(Part("me", section, line.removeprefix("Say:").strip().strip('"“”')))
        elif line and not NOTE.match(line):
            label = LABEL.match(line)
            plain.append(Part("video" if label and label[1] != "ME" else "me", section, line[label.end() if label else 0:].strip().strip('"“”')))
    return [p for p in say or plain if p.text]


def spoken(markdown: str) -> str:
    """Only what is said."""
    return "\n".join(p.text for p in parse(markdown) if not DIRECTION.fullmatch(p.text))


def plain(markdown: str) -> str:
    """The file without the brackets, to read from."""
    return re.sub(rf"^{MARK.pattern}", "", markdown, flags=re.M | re.I)


def write(parts: list[Part], title: str) -> str:
    return "\n\n".join([f"# {title}", *(f"[{p.who}{', ' + p.section if p.section else ''}] {p.text}" for p in parts)]) + "\n"


def check(sent) -> list[Part]:
    """What the page sent, or ValueError."""
    if not isinstance(sent, list) or not all(isinstance(p, dict) and p.get("who") in WHO and isinstance(p.get("text"), str)
                                             and isinstance(p.get("section"), str) for p in sent):
        raise ValueError("not a script")
    return [Part(p["who"], " ".join(re.sub(r"[\[\]]", "", p["section"]).split()), text) for p in sent if (text := " ".join(p["text"].split()))]


# -------- the file, and what it said before ----------------------------------


def load(folder: Path) -> str:
    path = folder / "script.md"
    return path.read_text() if path.exists() else ""


def version(folder: Path) -> str:
    return hashlib.sha256(load(folder).encode()).hexdigest()[:12]


def snapshot(folder: Path, text: str | None = None) -> None:
    """Keep this text (or what the file says now), unless it is empty or the last one kept."""
    text, kept = load(folder) if text is None else text, folder / "edit" / "script_history"
    last = max(kept.glob("*.md"), default=None)
    if parse(text) and not (last and last.read_text() == text):
        kept.mkdir(parents=True, exist_ok=True)
        (kept / f"{datetime.datetime.now():%Y-%m-%d %H%M%S %f}.md").write_text(text)


def before(folder: Path) -> dict | None:
    """The last version kept, when the script says something else now."""
    last = max((folder / "edit" / "script_history").glob("*.md"), default=None)
    parts = parse(last.read_text()) if last else []
    if not parts or parts == parse(load(folder)):
        return None
    return {"at": f"{last.stem[11:13]}:{last.stem[13:15]}", "day": last.stem[:10], "parts": [asdict(p) for p in parts]}


def versions(folder: Path) -> list[dict]:
    """Every version kept, the first draft first."""
    return [{"day": p.stem[:10], "at": f"{p.stem[11:13]}:{p.stem[13:15]}", "parts": [asdict(x) for x in parse(p.read_text())]}
            for p in sorted((folder / "edit" / "script_history").glob("*.md"))]


def save(folder: Path, name: str, sent, base: str, replace: bool = False) -> bool:
    """Write the page's paragraphs. False: the file changed since `base`, so they were only kept in the history.
    replace: the user chose to overwrite what is there; that is kept instead."""
    now, titles = load(folder), re.findall(r"^# (.+)$", load(folder), flags=re.M)
    text = write(check(sent), titles[-1] if titles else name)
    if version(folder) != base and not replace:
        snapshot(folder, text)
        return False
    if replace or now != write(parse(now), titles[-1] if titles else name):      # an older format loses its notes here
        snapshot(folder)
    tmp = folder / "script.md.tmp"
    tmp.write_text(text)
    tmp.replace(folder / "script.md")
    return True


# -------- the conversation ---------------------------------------------------


def chat(edit: Path) -> list[dict]:
    path = edit / "script_chat.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def say(edit: Path, who: str, text: str, about: dict | None = None) -> str:
    """Add a message; returns when it was said, which names it. about: the suggestion it answers."""
    text = text.strip() if isinstance(text, str) else ""
    if not text:
        raise ValueError("the message is empty")
    at = datetime.datetime.now().isoformat()
    edit.mkdir(exist_ok=True)
    with (edit / "script_chat.jsonl").open("a") as f:
        f.write(json.dumps({"at": at, "who": who, "text": text, **({"about": about} if about else {})}, ensure_ascii=False) + "\n")
    return at


def suggestions(edit: Path) -> list[dict]:
    path = edit / "script_notes.json"
    return json.loads(path.read_text()) if path.exists() else []


def visuals(edit: Path) -> list[dict]:
    path = edit / "visuals.json"
    return json.loads(path.read_text()) if path.exists() else []


def change_visuals(edit: Path, changes) -> None:
    """Changes made on the page, each {"was", "now"}: null `was` adds one, null `now` takes it out. The rest is left alone, since
    Claude may be writing there too. One reworded meanwhile is found by its quote."""
    good = {"quote": str, "kind": str, "show": str}
    if not isinstance(changes, list) or not all(
            isinstance(c, dict) and all(v is None or isinstance(v, dict) and all(isinstance(v.get(k), t) for k, t in good.items())
                                        and v["kind"] in KINDS for v in (c.get("was"), c.get("now"))) for c in changes):
        raise ValueError("not a list of what is on screen")
    if not changes:
        return
    now = visuals(edit)
    for was, new in ((c.get("was"), c.get("now")) for c in changes):
        at = next((i for i, v in enumerate(now) if v == was), None)
        if at is None and was:
            at = next((i for i, v in enumerate(now) if v["quote"] == was["quote"]), None)
        now[len(now) if at is None else at:len(now) if at is None else at + 1] = [new] if new else []
    edit.mkdir(exist_ok=True)
    tmp = edit / "visuals.json.tmp"
    tmp.write_text(json.dumps(now, indent=1, ensure_ascii=False) + "\n")
    tmp.replace(edit / "visuals.json")


def along(said: list[str], parts: list[Part], shown: list[dict]) -> list[dict]:
    """For each clip of a cut, by the words said in it: where it is in the script ("quote", within one paragraph, or None)
    and what is on screen over it ("visuals").
    ponytail: placed by its longest run of the same words, counting words from there; a clip with a lot of ad-libbing can be
    a few words off at its ends."""
    text = "\n".join(p.text for p in parts)
    marks = list(WORD.finditer(text))
    words = [m[0].lower().replace("’", "'") for m in marks]
    spans, quotes = [], []
    for says in said:
        mine = [w.lower().replace("’", "'") for w in WORD.findall(says)]
        a, b, n = SequenceMatcher(None, mine, words, autojunk=False).find_longest_match()
        if n < max(1, min(3, len(mine))):
            spans.append((0, 0))
            quotes.append(None)
            continue
        first, last = max(0, b - a), min(len(words), b - a + len(mine))
        spans.append((first, last))
        top, end = text.rfind("\n", 0, marks[b].start()) + 1, text.find("\n", marks[b].start())
        quotes.append(text[max(top, marks[first].start()):min(end if end >= 0 else len(text), marks[last - 1].end())])
    out = [{"quote": q, "visuals": []} for q in quotes]
    for v in shown:
        its = [w.lower().replace("’", "'") for w in WORD.findall(v["quote"])]
        at = next((i for i in range(len(words)) if its and words[i:i + len(its)] == its), None)
        if at is None:
            continue
        over = [min(last, at + len(its)) - max(first, at) for first, last in spans]
        if over and max(over) > 0:
            out[over.index(max(over))]["visuals"].append(v)
    return out


def dismiss(edit: Path, done: dict) -> None:
    left = [s for s in suggestions(edit) if s != done]
    (edit / "script_notes.json").write_text(json.dumps(left, indent=1, ensure_ascii=False) + "\n")


def clear(edit: Path, done: dict) -> None:
    """Take one of the score's marks, {"kind", "quote", ...} as the page shows it, out of story.json."""
    path = edit / "story.json"
    if not path.exists():
        return
    marks = json.loads(path.read_text())
    for kinds in (marks, marks.get("hook", {})):
        for kind, found in kinds.items():
            if isinstance(found, list):
                kinds[kind] = [m for m in found if {"kind": kind, **m} != done]
    path.write_text(json.dumps(marks, indent=1, ensure_ascii=False) + "\n")
