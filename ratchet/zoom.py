"""Zooms and automatic reframing (eyes centred on the upper third line)."""
from __future__ import annotations

import random

from .eyes import eyes_in


ZOOM_DEFAULTS = {"punch": 1.15, "push": 1.08, "pull": 1.08}
THIRDS = (0.5, 1 / 3)  # eyes: centred, upper third line
REFRAME_MAX = 1.2  # past this 1080p goes soft; clips needing more (face-cam corner layouts) keep their framing


def reframe_needed(ex: float, ey: float, tx: float = THIRDS[0], ty: float = THIRDS[1]) -> float:
    """Smallest zoom whose crop margin can move eye point (ex, ey) to (tx, ty)."""
    zx = tx / ex if ex < tx else (1 - tx) / (1 - ex)
    zy = ty / ey if ey < ty else (1 - ty) / (1 - ey)
    return max(1.0, zx, zy)


def reframe_plan(edl: dict, pts_for, cap: float | None = None) -> list[tuple[float, list[float]] | None]:
    """Per range: (base zoom, eyes) that centres the eyes on the thirds line, else None.
    Consecutive qualifying ranges of one source share ONE base scale (the largest any of them needs) so cuts
    don't jump in size, but each is anchored on its OWN eye median, so the face holds still across jump cuts
    even when the head moved between takes. pts_for(source) -> eye samples (eyes.track)."""
    cap = float(edl.get("reframe_max", REFRAME_MAX)) if cap is None else cap
    rs = edl["ranges"]
    ok = []
    for r in rs:
        z = r.get("zoom") or {}
        pt = None if (r.get("vf", edl.get("vf")) or "focus" in z or "eyes" in z) else \
            eyes_in(pts_for(r["source"]), float(r["start"]), float(r["end"]))
        ok.append(pt is not None and reframe_needed(*pt) <= cap)
    plan: list = [None] * len(rs)
    i = 0
    while i < len(rs):
        if not ok[i]:
            i += 1
            continue
        j = i
        while j + 1 < len(rs) and ok[j + 1] and rs[j + 1]["source"] == rs[i]["source"]:
            j += 1
        eyes = [eyes_in(pts_for(rs[k]["source"]), float(rs[k]["start"]), float(rs[k]["end"])) for k in range(i, j + 1)]
        base = round(min(cap, max(reframe_needed(*e) for e in eyes) + 0.005), 4)  # +0.005: drift room
        for k, e in zip(range(i, j + 1), eyes, strict=False):
            plan[k] = (base, [round(e[0], 4), round(e[1], 4)])
        i = j + 1
    return plan


def zoom_vf(z: dict, w: int, h: int, out_dur: float, clip_start: float = 0.0, speed: float = 1.0) -> str:
    """Animated zoom for one segment (runs after setpts, so t = output seconds from the clip start).

    EDL range field "zoom": {"type": "punch"|"push"|"pull", "to": 1.15, "at": <source s>, "ramp": 0.3,
                             "focus": [fx, fy], "overshoot": 1.2, "creep": 0.02, "drift": 1.0,
                             "eyes": [ex, ey], "target": [0.5, 0.333]}
      punch: zoom in at `at` (default clip start) over `ramp` s (0 = hard punch), hold to clip end
      push:  slow zoom 1 -> to across the whole clip      pull: to -> 1 across the clip
      eyes:  detected eye point (render fills it from eyes.py when there's no focus) -> the zoom pans so
             the eyes land on `target` (default: centred, upper third line), as far as the zoom margin allows
      focus: instead of eyes, a point that stays put ([0.5, 0.5] centre); used when no face is found
    Feel (what keeps it from looking mechanical; set any to 0 for the old rigid move):
      punch eases OUT (rushes in, settles) with a small overshoot (1.2 = lands ~5% past, eases back),
      then keeps creeping `creep` further over the hold instead of freezing; push/pull use a sine
      ease in-out; `drift` = slow handheld wander (~4px per 1.0 at 1080 wide) while zoomed.
      Unset `to`/`ramp` vary +-20% per clip (seeded by clip start, so re-renders are identical).
    Scale up then crop back to w x h, so the frame size never changes (concat needs uniform segments).
    """
    kind = z.get("type", "punch")
    rng = random.Random(f"{clip_start:.2f}:{kind}")
    to = 1.0 if kind == "hold" else float(z["to"]) if "to" in z else round(1 + (ZOOM_DEFAULTS[kind] - 1) * rng.uniform(0.8, 1.2), 4)
    if "eyes" in z:  # source point (ex, ey) -> output point (tx, ty)
        (ex, ey), (tx, ty) = z["eyes"], z.get("target", (0.5, 1 / 3))
    else:  # stationary point: lands where it already is
        ex, ey = tx, ty = z.get("focus", (0.5, 0.5))
    ex, ey, tx, ty = (float(v) for v in (ex, ey, tx, ty))
    if kind == "hold":  # reframe only: constant scale, no move
        zf = "1"
    elif kind == "punch":
        t0 = max(0.0, (float(z.get("at", clip_start)) - clip_start) / speed)
        ramp = float(z["ramp"]) if "ramp" in z else round(rng.uniform(0.24, 0.36), 3)
        c = float(z.get("overshoot", 1.2))
        if ramp <= 0:
            p = f"gte(t,{t0:.3f})"
        else:
            u = f"(clip((t-{t0:.3f})/{ramp:.3f},0,1)-1)"
            p = f"(1+{c + 1:.3f}*{u}*{u}*{u}+{c:.3f}*{u}*{u})"  # ease-out-back
        hold = max(out_dur - t0 - ramp, 1e-3)
        creep = float(z.get("creep", 0.02))
        zf = f"(1+{to - 1:.4f}*{p}+{creep:.4f}*clip((t-{t0 + ramp:.3f})/{hold:.3f},0,1))"
    else:
        q = f"clip(t/{max(out_dur, 1e-3):.3f},0,1)"
        p = f"(0.5-0.5*cos(PI*{q}))"  # sine ease in-out
        zf = f"(1+{to - 1:.4f}*{p if kind == 'push' else '(1-' + p + ')'})"
    zf = f"({float(z.get('base', 1.0)):.4f}*{zf})"  # reframe scale under the effect
    amp = float(z.get("drift", 0.0 if kind == "hold" else 1.0)) * 0.004 * w
    def wander(f1: float, f2: float) -> str:
        if amp <= 0:
            return ""
        a, b = rng.uniform(0, 6.283), rng.uniform(0, 6.283)
        return f"+{amp:.2f}*sin(2*PI*{f1}*t+{a:.2f})+{amp * 0.5:.2f}*sin(2*PI*{f2}*t+{b:.2f})"
    # crop's iw/ih are frozen at the FIRST frame's size (scale eval=frame resizes every frame, crop never
    # re-reads it), so recompute the zoomed size here instead of trusting iw/ih -- else the frame slides.
    zw, zh = f"(2*trunc({w}*{zf}/2))", f"(2*trunc({h}*{zf}/2))"
    x = f"clip({ex:.4f}*{zw}-{tx * w:.1f}{wander(0.13, 0.31)},0,{zw}-{w})"  # never past the zoomed frame;
    y = f"clip({ey:.4f}*{zh}-{ty * h:.1f}{wander(0.17, 0.23)},0,{zh}-{h})"  # zoom 1 -> margin 0 -> no move
    return (f"scale=w='{zw}':h='{zh}':eval=frame:flags=bicubic,crop={w}:{h}:x='{x}':y='{y}'")

