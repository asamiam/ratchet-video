"""A video's spec (edit/video.py) -> EDL + beats."""


from ratchet.cut import Clip, Take
from ratchet.spec import Version, script_for

ME, THEM = Take("me", "me.mov"), Clip("them", "them.mp4")
SCRIPT = [(THEM, [(0, 1)], "q"), (ME, [(1, 2), (3, 4)], "a"), (ME, [(5, 6)], "b", 2.6)]


def test_version_drops_windows_and_overrides_holds():
    v = Version(drop={(3, 4)}, hold={"b": 2.0})
    assert script_for(SCRIPT, v) == [(THEM, [(0, 1)], "q", 0), (ME, [(1, 2)], "a", 0), (ME, [(5, 6)], "b", 2.0)]
    assert script_for(SCRIPT, Version())[2] == (ME, [(5, 6)], "b", 2.6)


def test_item_left_empty_by_drops_is_skipped():
    assert [i[2] for i in script_for(SCRIPT, Version(drop={(0, 1)}))] == ["a", "b"]


def test_word_fixes_merge_across_takes_sharing_a_file():
    from ratchet.spec import word_fixes
    a, b = Take("me", "me.mov", word_fixes={1.0: "Qwen"}), Take("me", "me.mov", word_fixes={9.0: "shot."})
    assert word_fixes([(a, [], "x"), (THEM, [], "q"), (b, [], "y")]) == {"me@1.00": "Qwen", "me@9.00": "shot."}
