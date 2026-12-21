"""Where are the eyes? Samples a source at 4 fps with OpenCV's YuNet face detector and caches the
eye midpoint (largest face) as frame fractions -> <edit>/faces/<stem>.json. Zooms use it to put the
eyes on the upper rule-of-thirds line, face centred (render.py, when a zoom has no explicit focus).

Usage: python -m ratchet.eyes <video>   -> tracks + prints where the eyes sit
"""
from __future__ import annotations

import json
import statistics
import subprocess
from pathlib import Path

import numpy as np

from . import models
from .media import probe_size

FPS, WORK_W = 4, 640  # detection runs on a 640-wide copy: plenty for eyes, fast


def track(video: Path, cache_dir: Path) -> list[dict]:
    """[{t, ex, ey, s}] per sampled frame with a face (ex/ey = eye midpoint as frame fractions). Cached."""
    out = cache_dir / f"{video.stem}.json"
    if out.exists():
        return json.loads(out.read_text())
    import cv2
    w, h = probe_size(video)
    ww, wh = WORK_W, round(h * WORK_W / w / 2) * 2
    det = cv2.FaceDetectorYN.create(str(models.faces()), "", (ww, wh), score_threshold=0.7)
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(video), "-vf", f"fps={FPS},scale={ww}:{wh}",
                            "-f", "rawvideo", "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE)
    pts, n, size = [], 0, ww * wh * 3
    while len(buf := dec.stdout.read(size)) == size:
        _, faces = det.detect(np.frombuffer(buf, np.uint8).reshape(wh, ww, 3))
        if faces is not None and len(faces):
            f = max(faces, key=lambda r: r[2] * r[3])  # largest face
            # YuNet row: box x,y,w,h, right eye x,y, left eye x,y, nose, mouth corners, score
            pts.append({"t": round(n / FPS, 2), "ex": round(float(f[4] + f[6]) / 2 / ww, 4),
                        "ey": round(float(f[5] + f[7]) / 2 / wh, 4), "s": round(float(f[-1]), 3)})
        n += 1
    dec.wait()
    cache_dir.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(pts))
    return pts


def eyes_in(pts: list[dict], a: float, b: float) -> tuple[float, float] | None:
    """Median eye point over source [a, b] (median: one bad detection or a head turn can't yank the frame).
    Short clips borrow +-1s of context. None if the face isn't found in at least 2 samples."""
    for pad in (0.0, 1.0):
        sel = [p for p in pts if a - pad <= p["t"] <= b + pad]
        if len(sel) >= 2:
            return statistics.median(p["ex"] for p in sel), statistics.median(p["ey"] for p in sel)
    return None


if __name__ == "__main__":
    import sys
    v = Path(sys.argv[1]).resolve()
    pts = track(v, v.parent / "edit" / "faces")
    print(f"{len(pts)} samples with a face; eyes median x={statistics.median(p['ex'] for p in pts):.3f} "
          f"y={statistics.median(p['ey'] for p in pts):.3f}" if pts else "no face found")
