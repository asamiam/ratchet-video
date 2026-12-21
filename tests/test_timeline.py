"""Output-timeline math: where a source moment lands in the cut, and the beats file."""
import pytest

from ratchet.timeline import beats, out_len, out_time

R = "30/1"
RANGES = [{"source": "a", "start": 10.0, "end": 12.0}, {"source": "b", "start": 0.0, "end": 1.0},
          {"source": "a", "start": 20.0, "end": 21.0}]


def test_out_time_maps_source_moments_through_the_cut():
    assert out_time(RANGES, "a", 11.0, R) == pytest.approx(1.0)
    assert out_time(RANGES, "a", 20.5, R) == pytest.approx(3.5)
    assert out_time(RANGES, "a", 9.9, R) == pytest.approx(0.0)   # just before a kept range: its first frame
    assert out_time(RANGES, "a", 15.0, R) is None                # cut out


def test_beats_items_and_anchors():
    items = [("one", 0, 2), ("two", 2, 3)]
    b = beats(RANGES, items, {"x": ("a", 20.2, None), "y": ("a", 10.0, 11.5)}, R)
    assert b["item_one"] == [0.0, 3.0] and b["item_two"] == [3.0, 4.0]
    assert b["x"] == [pytest.approx(3.2), 4.0]       # open end -> end of the item holding it
    assert b["y"] == [0.0, 1.5]
    assert b["total"] == sum(out_len(r, R) for r in RANGES)
