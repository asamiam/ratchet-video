"""Window layout geometry and the platform safe zones."""
import re

import pytest

from ratchet import layout
from ratchet.render import overlay_y


def test_eyes_land_just_below_the_window_top():
    g = layout.filter_graph(3.0, 1080, 1920)
    ww = layout.WIN[2] - layout.WIN[0]
    s = ww / layout.W
    crop_y = int(re.search(rf"crop={ww}:\d+:0:(\d+),format=rgba\[w\]", g)[1])
    eyes_in_window = layout.EYE_Y * s - crop_y          # eyes' row inside the window
    assert eyes_in_window == pytest.approx(layout.EYE_OFF, abs=1)
    peek = int(re.search(rf"crop={ww}:(\d+):0:0\[pk\]", g)[1])
    assert peek == crop_y + layout.LINE + 2              # head band runs past the outline, so the line never crosses the face


def test_safe_zone():
    assert layout.safe((100, 300, 900, 1100))
    assert not layout.safe((100, 60, 900, 400))        # under the status bar / top UI
    assert not layout.safe((600, 800, 1000, 1000))     # under the right-rail buttons
    assert not layout.safe((100, 1500, 900, 1700))     # bottom UI: face only
    assert layout.safe(layout.card_box())              # where window-layout screen cards go


def test_card_box_keeps_9_16_and_clears_the_captions():
    x0, y0, x1, y1 = layout.card_box()
    assert (x1 - x0) / (y1 - y0) == pytest.approx(9 / 16, abs=0.01)
    assert y1 <= layout.CAPTION_TOP


def test_overlay_slides_up_from_below_when_asked():
    assert overlay_y({"y": 0, "start_in_output": 2}) == "0"
    e = overlay_y({"y": 0, "start_in_output": 2, "enter": "up"})
    f = lambda t: eval(e.split("'")[1], {"pow": pow, "clip": lambda v, a, b: min(max(v, a), b), "t": t})  # noqa: E731
    assert f(2.0) == 1920 and f(2.35) == 0 and 0 < f(2.1) < 1920
