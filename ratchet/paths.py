"""Where things live. The core kit (motion templates, default theme, skill) ships inside this package.
A workspace is the folder holding ratchet.toml (found from the cwd up, or $RATCHET_WORKSPACE): its videos/ and the
theme its ratchet.toml names (`theme = "theme"`). No workspace -> the cwd, core look."""
import os
import tomllib
from pathlib import Path

PKG = Path(__file__).resolve().parent
KIT = PKG / "kit"
MOTION = KIT / "motion"
SKILL = PKG / "skill"


def find_workspace(start: Path) -> Path:
    if os.environ.get("RATCHET_WORKSPACE"):
        return Path(os.environ["RATCHET_WORKSPACE"]).resolve()
    start = start.resolve()
    return next((p for p in (start, *start.parents) if (p / "ratchet.toml").exists()), start)


WORKSPACE = find_workspace(Path.cwd())
CONFIG = tomllib.loads((WORKSPACE / "ratchet.toml").read_text()) if (WORKSPACE / "ratchet.toml").exists() else {}
THEME = WORKSPACE / CONFIG["theme"] if CONFIG.get("theme") else None
VIDEOS = WORKSPACE / "videos"
CACHE = WORKSPACE / ".ratchet"  # generated, safe to delete


def edit_dir(folder: Path) -> Path:
    """The edit/ folder for footage in `folder` (a video folder, its footage/, or edit/ itself)."""
    if folder.name == "edit":
        return folder
    return (folder.parent if folder.name == "footage" else folder) / "edit"
