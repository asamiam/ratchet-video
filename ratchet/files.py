"""Files dropped on the dashboard: what you recorded goes to footage/, everything from elsewhere to resources/."""
from __future__ import annotations

import os
import shutil
import threading
from pathlib import Path

from .transcribe_local import VIDEO_EXT

PICTURES = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".heic"}
SOUND = {".wav", ".mp3", ".m4a", ".aac"}
FOLDERS = ("footage", "resources")
CHUNK = 1 << 20
NAMING = threading.Lock()


def listing(folder: Path) -> dict[str, list[dict]]:
    return {kind: [{"name": p.name, "size": p.stat().st_size, "v": int(p.stat().st_mtime)} for p in sorted((folder / kind).glob("*"))
                   if p.is_file() and not p.name.startswith(".")] for kind in FOLDERS}


def find(folder: Path, kind: str, name: str) -> Path:
    """One of the files listed, to look at. Never a path the browser made up."""
    if kind not in FOLDERS or name not in {f["name"] for f in listing(folder)[kind]} or Path(name).suffix.lower() not in VIDEO_EXT | PICTURES | SOUND:
        raise ValueError(f"no file called {name!r}")
    return folder / kind / name


def free_name(folder: Path, name: str) -> Path:
    """name, or "name 2" and so on: a file that is there is never replaced."""
    path, n = folder / name, 2
    while path.exists():
        path, n = folder / f"{Path(name).stem} {n}{Path(name).suffix}", n + 1
    return path


def receive(folder: Path, kind: str, name: str, size: int, stream, modified: float | None = None) -> dict:
    """Copy size bytes of stream into the video's folder. A picture is never footage. Nothing is left of a copy that stops."""
    ending = Path(name).suffix.lower()
    if kind not in FOLDERS or Path(name).name != name or "\\" in name or "\0" in name or name.startswith("."):
        raise ValueError("not a file for this video")
    if ending not in VIDEO_EXT | PICTURES | SOUND:
        raise ValueError(f"not a video, picture or sound file: {name}")
    if size <= 0:
        raise ValueError(f"empty file: {name}")
    home = folder / ("resources" if ending in PICTURES else kind)
    home.mkdir(exist_ok=True)
    if shutil.disk_usage(home).free < size + 1_000_000_000:
        raise ValueError(f"not enough room on this disk for {name}")
    part = home / f".{name}.{threading.get_ident()}.part"
    try:
        with part.open("wb") as out:
            left = size
            while left and (chunk := stream.read(min(CHUNK, left))):
                out.write(chunk)
                left -= len(chunk)
        if left:
            raise ValueError(f"stopped part way: {name}")
        if modified:
            os.utime(part, (modified, modified))     # so "the most recent one" still means when it was recorded
        with NAMING:
            final = free_name(home, name)
            part.rename(final)
    finally:
        part.unlink(missing_ok=True)
    return {"kind": home.name, "name": final.name}
