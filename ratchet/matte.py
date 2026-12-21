"""Remove the background from a recording -> ProRes 4444 .mov with real alpha (source untouched).

Robust Video Matting (temporal, so edges don't flicker frame to frame). Apple GPU (mps): ~13 fps at 1080x1920.
Keeps whatever touches the person (chair back, mic) -- those read as foreground.

Usage: python -m ratchet.matte <video> [-o out.mov] [--ss S] [--seconds N] [--vf FILTER] [--webm]
  --seconds N  only N seconds (alone: quick edge test before a full run)
  --ss S       start at S seconds. Matte only the pieces an edit uses, never a whole take:
               find the piece with sync.py, then --ss/--seconds it.
  --vf F       ffmpeg filter before matting (e.g. crop=1020:1020:450:40,scale=640:640): smaller = faster
Cached: an existing output newer than the source is reused.
  --webm       VP9 WebM with alpha instead (web / browser use)
Default output: <edit dir next to video>/matted/<stem>_alpha.mov
"""
from __future__ import annotations

import argparse
import functools
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import torch

from . import models
from .media import probe_size, probe_source_fps
from .paths import edit_dir


def downsample_ratio(w: int, h: int) -> float:
    # RVM guidance: internal resolution ~512px on the long side (0.25 at 4K, ~0.27 at 1080p)
    return min(512 / max(w, h), 1.0)


@functools.lru_cache(maxsize=1)
def _model():
    return models.matting()


def default_out(src: Path, ss: float = 0.0, seconds: float | None = None, ext: str = ".mov") -> Path:
    piece = f"_{ss:.2f}+{seconds or 0:.2f}_alpha" if ss else "_alpha_test" if seconds else "_alpha"  # test: a quick look, never cached
    return edit_dir(src.parent) / "matted" / f"{src.stem}{piece}{ext}"


def cut_out(src: Path, out: Path | None = None, ss: float = 0.0, seconds: float | None = None, vf: str | None = None,
            webm: bool = False, quiet: bool = False) -> Path:
    """Matte src (or its ss..ss+seconds piece, after the vf pre-filter) -> path of the alpha video. Cached."""
    src = Path(src).resolve()
    out = Path(out) if out else default_out(src, ss, seconds, ".webm" if webm else ".mov")
    out.parent.mkdir(parents=True, exist_ok=True)
    if out.resolve() == src:
        sys.exit("refusing to overwrite the source")
    if out.exists() and out.stat().st_mtime > src.stat().st_mtime and (ss or not seconds):
        return out
    w, h = probe_size(src)
    fps = probe_source_fps(src) or "30"
    model, dev = _model()
    dsr = downsample_ratio(w, h)

    limit = (["-ss", str(ss)] if ss else []) + (["-t", str(seconds)] if seconds else [])
    vfa = ["-vf", vf] if vf else []
    if vf:  # frame size after the pre-filter: run one frame through it
        png = subprocess.run(["ffmpeg", "-v", "error", *limit[:2], "-i", str(src), "-frames:v", "1", *vfa, "-f", "image2pipe",
                              "-vcodec", "png", "-"], capture_output=True, check=True).stdout
        w, h = int.from_bytes(png[16:20], "big"), int.from_bytes(png[20:24], "big")  # PNG IHDR
        dsr = downsample_ratio(w, h)
    dec = subprocess.Popen(["ffmpeg", "-v", "error", *limit, "-i", str(src), *vfa, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                           stdout=subprocess.PIPE)
    codec = (["-c:v", "libvpx-vp9", "-pix_fmt", "yuva420p", "-b:v", "0", "-crf", "30", "-c:a", "libopus"] if webm else
             ["-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-alpha_bits", "16", "-c:a", "pcm_s16le"])
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{w}x{h}", "-r", fps,
                            "-i", "-", *limit, "-i", str(src), "-map", "0:v", "-map", "1:a?", *codec, "-shortest", str(out)],
                           stdin=subprocess.PIPE)
    rec, n, t0, fsize = [None] * 4, 0, time.time(), w * h * 3
    with torch.no_grad():
        while True:
            buf = dec.stdout.read(fsize)
            if len(buf) < fsize:
                break
            x = torch.from_numpy(np.frombuffer(buf, np.uint8).reshape(h, w, 3).copy()).to(dev)
            x = x.permute(2, 0, 1)[None].float() / 255
            fgr, pha, *rec = model(x, *rec, dsr)
            rgba = torch.cat([x, pha], 1)[0].permute(1, 2, 0)  # original colours + matte (fgr shifts skin tone)
            enc.stdin.write((rgba.clamp(0, 1) * 255).byte().cpu().numpy().tobytes())
            n += 1
            if n % 150 == 0 and not quiet:
                print(f"  {n} frames, {n / (time.time() - t0):.1f} fps", flush=True)
    enc.stdin.close()
    if enc.wait() or dec.wait():
        sys.exit("ffmpeg failed")
    if not quiet:
        print(f"matted → {out} ({n} frames, {time.time() - t0:.0f}s)")
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("video", type=Path)
    ap.add_argument("-o", "--output", type=Path)
    ap.add_argument("--seconds", type=float)
    ap.add_argument("--ss", type=float, default=0.0)
    ap.add_argument("--vf")
    ap.add_argument("--webm", action="store_true")
    a = ap.parse_args()
    print(f"→ {cut_out(a.video, a.output, a.ss, a.seconds, a.vf, a.webm)}")


if __name__ == "__main__":
    main()
