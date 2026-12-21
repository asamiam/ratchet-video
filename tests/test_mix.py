"""Window layout mixes framings: window only while a graphic sits above me; word cues for animations."""
import pytest

from ratchet.layout import CAPTION_POS, mix
from ratchet.timeline import cue_times

R = "30/1"


def rng(beat, src="me", a=0.0, b=2.0, layout="window"):
    return {"source": src, "start": a, "end": b, "beat": beat, "layout": layout}


def test_takes_go_full_frame_unless_a_graphic_is_above():
    rr = [rng("talk"), rng("show"), rng("show", a=5, b=7), rng("clip", src="them", layout="full")]
    mix(rr, [{"start_in_output": 4.5, "duration": 3, "zone": "above"},          # over the 2nd half of "show"
             {"start_in_output": 0.0, "duration": 2}], R)                       # badge: no zone, no effect
    assert [r["layout"] for r in rr] == ["full", "window", "window", "full"]
    assert "caption_pos" not in rr[0] and rr[1]["caption_pos"] == list(CAPTION_POS) == rr[2]["caption_pos"]


def test_a_graphic_grazing_the_edge_does_not_count_and_force_wins():
    rr = [rng("a"), rng("b")]
    mix(rr, [{"start_in_output": 1.9, "duration": 3, "zone": "above"}], R, force={"a": "window", "b": "full"})
    assert [r["layout"] for r in rr] == ["window", "full"]
    rr = [rng("a"), rng("b")]
    mix(rr, [{"start_in_output": 1.9, "duration": 1.0, "zone": "above"}], R)   # 0.1s into a, 0.9s into b
    assert [r["layout"] for r in rr] == ["full", "window"]


def test_cue_times_follow_the_words_in_order_across_ranges():
    words = {"me": [{"type": "word", "text": w, "start": t, "end": t + .2} for w, t in
                    [("not", 1.0), ("for", 1.3), ("ads.", 1.6), ("For", 10.2), ("you", 10.5)]]}
    rr = [rng("x", src="them", a=0, b=3), rng("m", a=0.9, b=2.0), rng("m", a=10.0, b=11.0)]
    # each cue matches after the previous one ("for" -> the 2nd range's "For"); "them" fills the first 3s
    assert cue_times(rr, words, "m", ["not", "ADS", "for", "you"], R) == pytest.approx([3.1, 3.7, 4.3, 4.6])
