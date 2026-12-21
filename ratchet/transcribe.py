"""Transcribe a project, fully local: faster-whisper -> forced alignment -> takes_packed.md.

One command for the whole step (no API keys, no paid service):
  1. transcribe_local  every video in <footage> -> <edit>/transcripts/<stem>.json
  2. align             forced alignment (torchaudio MMS_FA); Whisper word times drift 0.2-0.5s
  3. pack              -> <edit>/takes_packed.md
Each step is cached per source, so re-running only does new footage.

Usage: python -m ratchet.transcribe "<project>"   (project folder with footage/ and edit/; or a footage dir)
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path



def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    p = Path(sys.argv[1]).resolve()
    project = p.parent if p.name == "footage" else p
    footage, edit = project / "footage", project / "edit"
    for step in (["ratchet.transcribe_local", footage, "--edit-dir", edit],
                 ["ratchet.align", edit, "--sources-dir", footage],
                 ["ratchet.pack", "--edit-dir", edit]):
        subprocess.run([sys.executable, "-m", step[0], *map(str, step[1:])], check=True)
    print(edit / "takes_packed.md")


if __name__ == "__main__":
    main()
