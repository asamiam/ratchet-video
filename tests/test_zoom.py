import math
import re

from ratchet.zoom import zoom_vf


def zoom_at(vf: str, t: float) -> float:
    """Evaluate the scale width expression at time t -> zoom factor (python stand-in for ffmpeg eval)."""
    expr = re.search(r"scale=w='\(2\*trunc\(1080\*(.*)/2\)\)':h=", vf).group(1)
    env = {"t": t, "PI": math.pi, "cos": math.cos, "sin": math.sin, "gte": lambda a, b: float(a >= b),
           "trunc": math.trunc, "clip": lambda v, lo, hi: min(max(v, lo), hi)}
    return eval(expr, env)


def test_punch_feel():
    vf = zoom_vf({"type": "punch", "at": 4.0, "to": 1.15, "ramp": 0.3}, 1080, 1920, 3.4, clip_start=2.0)
    assert "crop=1080:1920" in vf
    assert zoom_at(vf, 1.99) == 1.0                      # nothing before the word (at 4.0 src = 2.0s in)
    assert zoom_at(vf, 2.1) > 1.0 + 0.15 * 0.6           # ease-out: most of the move in the first third
    assert max(zoom_at(vf, 2 + k / 100) for k in range(31)) > 1.15  # overshoots ...
    assert abs(zoom_at(vf, 2.3) - 1.15) < 1e-6           # ... and settles exactly on target
    assert zoom_at(vf, 3.4) > zoom_at(vf, 2.5) > 1.15    # keeps creeping during the hold


def test_variation_is_seeded():
    a = zoom_vf({"type": "punch"}, 1080, 1920, 3, clip_start=2.0)
    assert a == zoom_vf({"type": "punch"}, 1080, 1920, 3, clip_start=2.0)  # re-render identical
    assert a != zoom_vf({"type": "punch"}, 1080, 1920, 3, clip_start=9.0)  # different clip, different feel


def test_push_pull_and_rigid_mode():
    push = zoom_vf({"type": "push", "to": 1.08}, 1080, 1920, 4.0)
    assert zoom_at(push, 0) == 1.0 and abs(zoom_at(push, 4.0) - 1.08) < 1e-9
    assert zoom_at(push, 0.4) - 1 < 0.08 * 0.1 * 0.5     # sine ease: slow start
    pull = zoom_vf({"type": "pull", "to": 1.08}, 1080, 1920, 4.0)
    assert abs(zoom_at(pull, 0) - 1.08) < 1e-9 and zoom_at(pull, 4.0) == 1.0
    rigid = zoom_vf({"type": "punch", "drift": 0, "creep": 0, "overshoot": 0, "ramp": 0, "at": 1, "to": 1.15}, 1080, 1920, 3)
    assert "sin(" not in rigid and zoom_at(rigid, 0.5) == 1.0 and zoom_at(rigid, 1.5) == 1.15


def offsets_at(vf: str, t: float, z: float) -> tuple[float, float]:
    """Crop x, y at time t (z unused: the expression must carry the zoomed size itself -- crop's iw is
    frozen at the first frame in ffmpeg, so an `iw` in here would be the bug)."""
    env = {"t": t, "PI": math.pi, "sin": math.sin, "cos": math.cos, "gte": lambda a, b: float(a >= b),
           "trunc": math.trunc, "clip": lambda v, lo, hi: min(max(v, lo), hi)}
    x, y = re.search(r"crop=1080:1920:x='(.*)':y='(.*)'", vf).groups()
    assert "iw" not in x and "ih" not in y
    return eval(x, env), eval(y, env)


def test_eyes_land_on_upper_third_centred():
    vf = zoom_vf({"type": "punch", "to": 1.2, "eyes": [0.45, 0.36], "drift": 0}, 1080, 1920, 3)
    x, y = offsets_at(vf, 2.0, None)
    zw = 2 * math.trunc(1080 * zoom_at(vf, 2.0) / 2)
    zh = zw * 1920 / 1080
    assert abs((0.45 * zw - x) / 1080 - 0.5) < 2e-3               # eyes centred horizontally
    assert abs((0.36 * zh - y) / 1920 - 1 / 3) < 2e-3             # eyes on the upper third line
    assert offsets_at(vf, 0, 1.0) == (0, 0)                      # unzoomed: no margin, frame untouched
    far = zoom_vf({"type": "punch", "to": 1.1, "eyes": [0.9, 0.9], "drift": 0, "creep": 0}, 1080, 1920, 3)
    assert offsets_at(far, 2.0, 1.1) == (108.0, 192.0)          # can't reach: pans as far as the zoom allows


def test_reframe_needed_and_plan():
    from ratchet.zoom import reframe_needed, reframe_plan
    assert reframe_needed(0.5, 1 / 3) == 1.0
    assert abs(reframe_needed(0.42, 0.31) - 0.5 / 0.42) < 1e-9          # horizontal is the binding side
    assert abs(reframe_needed(0.6, 0.5) - (2 / 3) / 0.5) < 1e-9          # eyes low: needs 1.33x
    face = [{"t": t / 4, "ex": 0.45, "ey": 0.31} for t in range(80)]  # talking head 0-20s
    corner = [{"t": t / 4, "ex": 0.75, "ey": 0.8} for t in range(80, 160)]  # face cam corner 20-40s
    pts = lambda src: face + corner
    edl = {"ranges": [{"source": "A", "start": 1, "end": 4}, {"source": "A", "start": 5, "end": 9, "zoom": {"type": "punch"}},
                      {"source": "A", "start": 25, "end": 30}, {"source": "A", "start": 12, "end": 14, "zoom": {"focus": [.5, .5]}}]}
    plan = reframe_plan(edl, pts)
    assert plan[0][0] == plan[1][0] and abs(plan[0][0] - (0.5 / 0.45 + 0.005)) < 1e-3  # one shared base across the cut
    moved = [dict(p, ex=0.43) if 5 <= p["t"] <= 9 else p for p in face]  # head shifted left in the 2nd take
    plan2 = reframe_plan(edl, lambda src: moved + corner)
    assert plan2[1][1][0] == 0.43 and plan2[0][1][0] == 0.45            # each clip anchored on its own eyes
    assert plan2[0][0] == plan2[1][0] and abs(plan2[0][0] - (0.5 / 0.43 + 0.005)) < 1e-3
    assert plan[2] is None and plan[3] is None  # corner needs > cap; explicit focus wins
    vf = zoom_vf({"type": "hold", "base": plan[0][0], "eyes": plan[0][1]}, 1080, 1920, 3)
    x, y = offsets_at(vf, 1.0, plan[0][0])
    assert abs((0.45 * 1080 * plan[0][0] - x) / 1080 - 0.5) < 0.003 and "sin(" not in vf  # centred, no drift
