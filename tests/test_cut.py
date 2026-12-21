"""Cutting takes into ranges: word-safe padding, pauses, splices, holds; and clips from other creators."""
import numpy as np
import pytest

from ratchet.cut import Clip, Take, clip_ranges, quiet_run, take_ranges

STEP = 0.01


def env(speech, n=1000, loud=-20.0, quiet=-80.0):
    """10ms dB envelope with speech over the given (start, end) second spans."""
    db = np.full(n, quiet)
    for a, b in speech:
        db[round(a / STEP):round(b / STEP)] = loud
    return db


def w(text, a, b):
    return {"type": "word", "text": text, "start": a, "end": b}


ME = Take("me", "x.mov")


def test_quiet_run_finds_first_silence_of_needed_length():
    db = env([(1.0, 2.0)])
    assert quiet_run(db, -60, 1.5, +1, 0.10, 1.0) == pytest.approx(2.0)   # end of speech
    assert quiet_run(db, -60, 1.5, -1, 0.06, 1.0) == pytest.approx(0.99)  # last quiet sample before onset
    assert quiet_run(db, -60, 1.5, +1, 0.10, 0.2) == pytest.approx(1.7)   # none within limit -> t + limit


def test_one_phrase_gets_pre_and_post_pad_from_the_sound_not_the_asr():
    db = env([(1.0, 2.0)])
    words = [w("hi", 1.05, 1.4), w("there", 1.45, 1.8)]  # ASR end runs early (sound to 2.0)
    (r,) = take_ranges(ME, [(1.05, 1.8)], words, db, -60)
    assert r["start"] == pytest.approx(0.99 - ME.pre, abs=0.011)
    assert r["end"] == pytest.approx(2.0 + ME.post, abs=0.011)
    assert r["source"] == "me"


def test_short_pause_plays_in_real_time_long_pause_is_cut_tight():
    db = env([(1.0, 1.5), (1.9, 2.4), (4.0, 4.5)])
    words = [w("a", 1.0, 1.5), w("b", 1.9, 2.4), w("c", 4.0, 4.5)]
    rs = take_ranges(ME, [(1.0, 4.5)], words, db, -60)
    assert len(rs) == 2                       # 0.4s pause kept, 1.6s pause removed
    assert rs[0]["end"] == pytest.approx(2.4 + ME.pause_post, abs=0.011)
    assert rs[1]["start"] == pytest.approx(3.99 - ME.pause_pre, abs=0.011)


def test_never_cuts_into_a_neighbouring_unused_word():
    db = env([(0.5, 0.95), (1.0, 2.0)])
    words = [w("um", 0.5, 0.95), w("hello", 1.0, 2.0)]
    (r,) = take_ranges(ME, [(1.0, 2.0)], words, db, -60)
    assert r["start"] >= 0.95 + 0.03 - 1e-9


def test_hold_extends_the_last_range():
    db = env([(1.0, 2.0)])
    (r,) = take_ranges(ME, [(1.0, 2.0)], [w("x", 1.0, 2.0)], db, -60, hold=2.5)
    assert r["end"] == pytest.approx(2.0 + ME.post + 2.5, abs=0.011)


def test_ghost_words_are_ignored():
    take = Take("me", "x.mov", ghosts=(3.0,))
    env([(1.0, 2.0)])
    words = [w("x", 1.0, 2.0), w("ghost", 3.0, 3.2)]
    assert take.words(words) == [words[0]]


def test_clip_ranges_pad_first_start_last_end_and_join_tight():
    c = Clip("them", "s.mp4", vf="scale=1080:1920")
    rs = clip_ranges(c, [(1.0, 2.0), (5.0, 6.0, 0.2)])
    assert [(r["start"], r["end"]) for r in rs] == [(0.9, 2.06), (4.95, 6.2)]
    assert all(r["vf"] == "scale=1080:1920" and r["captions"] is False for r in rs)
    assert clip_ranges(c, [(0.05, 1.0)])[0]["start"] == 0  # never before the file starts
    assert clip_ranges(c, [(1.0, 2.0)])[-1]["end"] == 2.0 + c.post
