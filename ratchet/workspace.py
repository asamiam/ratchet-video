"""ratchet init "<folder>": a new workspace = ratchet.toml, videos/, lessons.md, CLAUDE.md, a starter theme (a copy of the
core theme.toml to change, THEME.md for the voice, assets/, motion/) and the ratchet skill linked into .claude/.
Never overwrites a file that's already there, so it's safe to re-run (e.g. to re-link the skill after moving core)."""
from __future__ import annotations

import argparse
import os
import shutil
from pathlib import Path

from .paths import KIT, SKILL


def init(root: Path) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    for src in (KIT / "workspace").rglob("*"):
        dst = root / src.relative_to(KIT / "workspace")
        dst = dst.with_name(".gitignore") if dst.name == "gitignore" else dst  # ponytail: packaging drops dotfiles
        if src.is_dir():
            dst.mkdir(exist_ok=True)
        elif not dst.exists():
            shutil.copy(src, dst)
    if not (root / "theme" / "theme.toml").exists():
        shutil.copy(KIT / "theme.toml", root / "theme" / "theme.toml")
    for d in ("videos/in progress", "videos/published"):
        (root / d).mkdir(parents=True, exist_ok=True)
    link = root / ".claude" / "skills" / "ratchet"
    link.parent.mkdir(parents=True, exist_ok=True)
    if link.is_symlink() or not link.exists():
        link.unlink(missing_ok=True)
        link.symlink_to(os.path.relpath(SKILL, link.parent))
    return root


def main() -> None:
    ap = argparse.ArgumentParser(prog="ratchet init", description=__doc__)
    ap.add_argument("folder", type=Path, nargs="?", default=Path("."))
    root = init(ap.parse_args().folder.resolve())
    print(f"workspace ready: {root}\n  make it yours: theme/theme.toml (colours, fonts), theme/THEME.md (voice), "
          f"theme/assets/ (sting.mp4, logo.png)\n  then: ratchet new \"<Topic>\"")


if __name__ == "__main__":
    main()
