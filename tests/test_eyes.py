

from ratchet.eyes import eyes_in


def test_eyes_in_median_and_padding():
    pts = [{"t": t / 4, "ex": 0.5, "ey": 0.3} for t in range(40)]
    pts[10] = {"t": 2.5, "ex": 0.9, "ey": 0.9}  # one wild detection
    assert eyes_in(pts, 1.0, 4.0) == (0.5, 0.3)
    assert eyes_in(pts, 20, 30) is None
    assert eyes_in([{"t": 5.0, "ex": .4, "ey": .2}, {"t": 5.25, "ex": .4, "ey": .2}], 5.6, 5.8) == (.4, .2)  # padded
