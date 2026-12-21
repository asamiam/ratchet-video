"""Set up a new video idea folder: videos/in progress/<YYYY-MM-DD> <Topic>/ with script + footage/resources/edit/publish.

The script lives as script.md (format: ratchet.script). --docx exports it to script.docx, without the notes in brackets, to
read while recording or share.

Usage:
  python -m ratchet.project "Food Tracking" [--script draft.md] [--date 2026-12-01]
  python -m ratchet.project --docx "videos/in progress/2026-12-01 Food Tracking"
  python -m ratchet.project --publish "videos/in progress/2026-12-01 Food Tracking" edit/final.mp4=YouTube edit/final_social.mp4="TikTok IG FB"
    -> copies each render to publish/"<date> <Topic> - <label>.mp4" and moves the folder to
       videos/published/"<date> <Topic>" (same depth, so relative EDL paths keep working). Republishing keeps the first publish date.
       Every render needs its thumbnail (final_<ver>.mp4 -> thumb_<ver>.jpg, from thumbnail.py); it is copied
       alongside as "<date> <Topic> - <label>.jpg". Missing thumb -> refuses before copying anything.
       edit/copy.md (per-platform post text, rules in the skill's guides/posting.md) is required too -> publish/"<date> <Topic> - copy.md".
"""
from __future__ import annotations

import argparse
import datetime
import re
import shutil
import subprocess
from pathlib import Path

from .paths import KIT, VIDEOS
from .script import plain

IN_PROGRESS, PUBLISHED = VIDEOS / "in progress", VIDEOS / "published"
SUBDIRS = ("footage", "resources", "edit", "publish")


def export_docx(folder: Path) -> Path:
    out = folder / "script.docx"
    subprocess.run(["pandoc", "-f", "markdown", "-o", str(out)], input=plain((folder / "script.md").read_text()), text=True, check=True)
    return out


def create(topic: str, date: str, script: str = "") -> Path:
    """The folder of a new video. script: its first draft."""
    folder = IN_PROGRESS / f"{date} {topic}"
    if folder.exists():
        raise SystemExit(f"already exists: {folder}")  # never clobber an idea
    for d in SUBDIRS:
        (folder / d).mkdir(parents=True)
    (folder / "script.md").write_text(script or f"# {topic}\n")
    shutil.copy(KIT / "video.py", folder / "edit" / "video.py")
    if script:
        export_docx(folder)
    return folder


def thumbnail(render: Path) -> Path:
    """The picture for a finished video: thumb_<ver>.jpg, else the vertical one every version can use."""
    own = render.with_name(render.stem.replace("final", "thumb", 1) + ".jpg")
    return own if own.exists() else render.with_name("thumb_mobile.jpg")


def publish(folder: Path, items: list[str], date: str, keep: bool = False) -> Path:
    """keep: the folder holds more video ideas -- copy the finished files to published/<date> <topic>/publish/ and leave it."""
    m = re.match(r"(\d{4}-\d{2}-\d{2} )?(.+)", folder.name)
    if folder.parent == PUBLISHED:  # republish: keep the original publish date
        date = m[1].strip()
    topic = m[2]
    copy = folder / "edit" / "copy.md"
    new = PUBLISHED / f"{date} {topic}"
    out = (new if keep else folder) / "publish"
    out.mkdir(parents=True, exist_ok=True)
    if not copy.exists():
        raise SystemExit(f"no {copy}: write the posts first (rules: the ratchet skill's guides/posting.md)")
    for it in items:  # check every thumb first: never a half-done publish
        src = Path(it.partition("=")[0])
        thumb = thumbnail(folder / src)
        if not thumb.exists():
            raise SystemExit(f"no thumbnail {thumb.name} for {src.name}: run ratchet thumbnail \"{folder}\" (edit/thumb.json)")
    for it in items:
        src, _, label = it.partition("=")
        src = (folder / src) if not Path(src).is_absolute() else Path(src)
        if not src.exists() or not label:
            raise SystemExit(f"need <file>=<label> with an existing file: {it}")
        dst = out / f"{date} {topic} - {label}{src.suffix}"
        shutil.copy2(src, dst)
        shutil.copy2(thumbnail(src), dst.with_suffix(".jpg"))
        print(f"  {dst.name} (+ .jpg thumbnail)")
    shutil.copy2(copy, out / f"{date} {topic} - copy.md")
    if keep:
        return out
    if new != folder:
        if new.exists():
            raise SystemExit(f"already exists: {new}")
        PUBLISHED.mkdir(exist_ok=True)
        folder.rename(new)
    return new


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("topic", nargs="?")
    ap.add_argument("--script", type=Path, help="markdown draft to use as script.md")
    ap.add_argument("--date", default=datetime.date.today().isoformat())
    ap.add_argument("--docx", type=Path, help="re-export script.docx for an existing folder")
    ap.add_argument("--publish", type=Path, help="mark a folder published; topic args become <file>=<label> items")
    ap.add_argument("--keep", action="store_true", help="with --publish: copy into published/, don't move the folder")
    ap.add_argument("items", nargs="*")
    a = ap.parse_args()
    if a.publish:
        print(publish(a.publish.resolve(), ([a.topic] if a.topic else []) + a.items, a.date, a.keep))
        return
    if a.docx:
        print(export_docx(a.docx.resolve()))
        return
    if not a.topic:
        ap.error("topic required")
    print(create(a.topic, a.date, a.script.read_text() if a.script else ""))


if __name__ == "__main__":
    main()
