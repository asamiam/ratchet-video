"""Short-form "window" layout: speaker in a rounded window across the bottom, head cut out and peeking over
its top edge, the theme's grid background behind (theme.toml [window.<dark|light>]), the top ~60% free for graphics.

EDL: "layout": "window" on the EDL (default for every range) or per range ("full" = normal full frame);
"theme": "dark" | "light". render.py calls apply() on each extracted segment (one extra encode of it);
the head matte is cached per range in edit/matted/win_<hash>.mov.
Assumes the segment's eyes sit on the upper third line (reframe / mobile crop do that).

Safe zones on 1080x1920 (TikTok/Reels/Shorts UI): no text above y 130, right of x 920 between y 700-1560,
or below y 1560 (face only there). Graphics go in y 130-1130; captions: ratchet captions --preset window.
Full-screen moment: an overlay with "enter": "up" slides in over the window (render.py).
"""
from __future__ import annotations

import hashlib
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from .media import probe_duration, probe_size
from . import theme as brand
from .paths import CACHE
from .timeline import frames_out, out_len

W, H = 1080, 1920
WIN = (70, 1330, 1010)  # window left, top, right; runs off the bottom edge
RADIUS, LINE = 44, 5
EYE_Y, EYE_OFF = H / 3, 95  # eyes on the third line in the segment -> this far below the window top
# Platform UI (TikTok / Reels / Shorts) covers these on 1080x1920: keep text and graphics out
SAFE_TOP, SAFE_BOTTOM = 130, 1560          # status/top bar; caption, handle, music (face only below)
RAIL_X, RAIL_Y = 920, (700, 1560)           # right-rail buttons
CAPTION_TOP = 1060                          # captions.py "window" preset sits from here to the head
CAPTION_POS = (540, 1130)                   # caption bottom-centre over a window range (the head starts below)
MIN_OVERLAP = 0.3                           # s a graphic must cover a line to put it in the window
HEADER_BOTTOM = 320                         # motion header template (kicker, title, underline)


def mix(ranges: list[dict], overlays: list[dict], rate: str, force: dict | None = None) -> list[dict]:
    """Window versions mix framings per script line (beat): a line stays in the window only while a graphic sits
    above the speaker (an overlay with zone "above" covering it >= MIN_OVERLAP s); otherwise full frame, eyes on the third
    line. force: beat -> "window" | "full". Changes window ranges in place (captions move above the head)."""
    force, spans, t = force or {}, {}, 0.0
    for r in ranges:
        d = out_len(r, rate)
        if r.get("layout") == "window":
            spans.setdefault(r["beat"], []).append((t, t + d))
        t += d
    above = [(o["start_in_output"], o["start_in_output"] + o["duration"]) for o in overlays if o.get("zone") == "above"]
    keep = {b for b, ss in spans.items()
            if force.get(b, "window" if any(min(b1, o1) - max(a1, o0) >= MIN_OVERLAP
                                            for a1, b1 in ss for o0, o1 in above) else "full") == "window"}
    for r in ranges:
        if r.get("layout") == "window":
            if r["beat"] in keep:
                r["caption_pos"] = list(CAPTION_POS)
            else:
                r["layout"] = "full"
    return ranges


def safe(box: tuple[int, int, int, int]) -> bool:
    """box (x0, y0, x1, y1) clear of the platform UI."""
    x0, y0, x1, y1 = box
    rail = x1 > RAIL_X and y1 > RAIL_Y[0] and y0 < RAIL_Y[1]
    return y0 >= SAFE_TOP and y1 <= SAFE_BOTTOM and not rail


def card_box(top: int = HEADER_BOTTOM + 20, bottom: int = CAPTION_TOP - 20) -> tuple[int, int, int, int]:
    """Where a 9:16 screen recording goes in the graphics zone, centred."""
    h = (bottom - top) // 2 * 2
    w = round(h * 9 / 16) // 2 * 2
    return (W - w) // 2, top, (W + w) // 2, top + h


def palette(theme: str) -> dict:
    """theme.toml [window.<theme>]: bg, wash1, wash2, grid, outline."""
    return brand.get()["window"][theme]


def key(theme: str) -> str:
    return hashlib.sha1(repr(sorted(palette(theme).items())).encode()).hexdigest()[:8]


def grid_png(theme: str, k: float = 2.0) -> Path:
    """Background at phone scale (k = CSS px -> video px): two colour washes + a 46px grid masked to fade out from
    the top centre. Cached by its colours, so editing theme.toml rebuilds it."""
    p = CACHE / f"grid_{theme}_{key(theme)}.png"
    if p.exists():
        return p
    p.parent.mkdir(parents=True, exist_ok=True)
    pal = palette(theme)
    bg, w1, w2, gr = pal["bg"], pal["wash1"], pal["wash2"], pal["grid"]
    vmin = min(W, H)
    y, x = np.mgrid[0:H, 0:W].astype(np.float32)
    img = np.ones((H, W, 3), np.float32) * np.array(bg, np.float32)

    def layer(rgb, a):  # a: per-pixel alpha
        nonlocal img
        img = img * (1 - a[..., None]) + np.array(rgb, np.float32) * a[..., None]

    d = lambda cx, cy: np.hypot(x - cx, y - cy)  # noqa: E731
    layer(w2[:3], w2[3] * np.clip(1 - d(.05 * W, H) / (.55 * vmin), 0, 1))
    layer(w1[:3], w1[3] * np.clip(1 - d(.5 * W, -.05 * H) / (.682 * vmin), 0, 1))
    cell, lw = 46 * k, max(1, round(k))
    on = ((x + .5 * k) % cell < lw) | ((y + .5 * k) % cell < lw)
    mask = np.clip((1.425 * vmin - d(.5 * W, 0)) / ((1.425 - .75) * vmin), 0, 1)
    layer(gr[:3], gr[3] * on * mask)
    Image.fromarray(img.round().astype(np.uint8)).save(p)
    return p


def _pngs(edit_dir: Path, theme: str) -> tuple[Path, Path]:
    """Window shape mask (rounded top corners) + full-frame outline, cached in edit/layout/."""
    d = edit_dir / "layout"
    d.mkdir(exist_ok=True)
    x0, y0, x1 = WIN
    mask, chrome = d / "window_mask.png", d / f"window_chrome_{theme}_{key(theme)}.png"
    if not mask.exists():
        m = Image.new("L", (x1 - x0, H - y0), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, x1 - x0 - 1, H - y0 + RADIUS], RADIUS, fill=255)
        m.save(mask)
    if not chrome.exists():
        c = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(c).rounded_rectangle([x0, y0, x1 - 1, H + RADIUS], RADIUS, outline=(*palette(theme)["outline"], 255), width=LINE)
        c.save(chrome)
    return mask, chrome


def head_matte(seg: Path, edit_dir: Path, key: str) -> Path:
    from .matte import cut_out
    out = edit_dir / "matted" / f"win_{hashlib.sha1(key.encode()).hexdigest()[:12]}.mov"
    # half size: only the head above the window is used, and matting runs ~4x faster
    return out if out.exists() else cut_out(seg, out, vf="scale=540:-2", quiet=True)


def filter_graph(dur: float, out_w: int, out_h: int) -> str:
    x0, y0, x1 = WIN
    ww = x1 - x0
    s = ww / W
    sh = round(H * s / 2) * 2
    yf = round(y0 + EYE_OFF - EYE_Y * s)  # where the scaled frame's top lands
    return (f"[0:v]format=rgba[bg];"
            f"[1:v]scale={ww}:{sh}:flags=lanczos,crop={ww}:{H - y0}:0:{y0 - yf},format=rgba[w];"
            f"[w][2:v]alphamerge[wm];"
            f"[bg][wm]overlay={x0}:{y0}:shortest=1[a];[a][3:v]overlay=0:0[b];"
            f"[4:v]scale={ww}:{sh}:flags=lanczos,crop={ww}:{y0 - yf + LINE + 2}:0:0[pk];"  # past the outline, so it runs behind the speaker
            f"[b][pk]overlay={x0}:{yf},scale={out_w}:{out_h},format=yuv420p[v]")


def apply(seg: Path, edit_dir: Path, key: str, theme: str = "dark", rate: str = "30") -> None:
    """Rewrite an extracted segment (any size, 9:16) into the window layout, in place."""
    out_w, out_h = probe_size(seg)
    dur = probe_duration(seg)
    mask, chrome = _pngs(edit_dir, theme)
    matte = head_matte(seg, edit_dir, key)
    tmp = seg.with_name(seg.stem + "_win" + seg.suffix)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-loop", "1", "-i", str(grid_png(theme)), "-i", str(seg),
                    "-loop", "1", "-i", str(mask), "-loop", "1", "-i", str(chrome), "-i", str(matte),
                    "-filter_complex", filter_graph(dur, out_w, out_h), "-map", "[v]", "-map", "1:a",
                    "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-r", rate,
                    "-frames:v", str(frames_out(dur, 1.0, rate)), "-c:a", "copy", str(tmp)], check=True)
    tmp.replace(seg)

