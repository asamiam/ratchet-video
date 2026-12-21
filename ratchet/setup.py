"""Finish an install: check the tools, fetch every model into the environment, render one graphic.

Usage: ratchet setup            tools + models + the graphics renderer (about 4.5 GB on first run, then instant)
       ratchet setup --check    only check the tools; downloads nothing
"""
from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import models, motion

NODE_MIN = 22


def tool_problems() -> list[str]:
    """What is missing on this machine, one fixable line each."""
    out = [f"{t} not found: conda env create -f environment.yml" for t in ("ffmpeg", "ffprobe", "node", "npx", "pandoc")
           if not shutil.which(t)]
    if shutil.which("ffmpeg"):
        filters = subprocess.run(["ffmpeg", "-hide_banner", "-filters"], capture_output=True, text=True).stdout.split()
        if "ass" not in filters:
            out.append(f"{shutil.which('ffmpeg')} can't draw captions (no libass): use conda-forge's ffmpeg")
        scale = subprocess.run(["ffmpeg", "-hide_banner", "-h", "filter=scale"], capture_output=True, text=True).stdout
        if "out_transfer" not in scale:
            out.append(f"{shutil.which('ffmpeg')} is too old to convert HDR footage: 8+ needed")
    if shutil.which("node"):
        version = subprocess.run(["node", "--version"], capture_output=True, text=True).stdout.strip()
        if int(version.lstrip("v").split(".")[0]) < NODE_MIN:
            out.append(f"node {version} is too old: {NODE_MIN}+ needed")
    return out


def main() -> None:
    ap = argparse.ArgumentParser(prog="ratchet setup", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--check", action="store_true")
    check = ap.parse_args().check
    if problems := tool_problems():
        sys.exit("\n".join(problems))
    print("tools ok")
    if check:
        return
    for name, load in models.ALL.items():
        print(f"model: {name} ...", flush=True)
        load()
    print("graphics renderer ...", flush=True)
    subprocess.run(["npx", "--yes", motion.HF, "browser", "ensure"], check=True, stdout=subprocess.DEVNULL)
    with tempfile.TemporaryDirectory() as td:
        motion.render("badge", "mobile", 0.5, {}, Path(td) / "badge.mov")
    print(f"ready. Models: {models.HOME}")


if __name__ == "__main__":
    main()
