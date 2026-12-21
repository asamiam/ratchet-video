"""Overlay entries and cache keys."""
from pathlib import Path

import pytest

from ratchet.overlays import Overlays, cached, entry, motion_key


def test_entry_is_relative_to_edit_and_rounded():
    e = entry(Path("/v/edit/animations/mobile/a.mov"), Path("/v/edit"), 1.23456, 2.0, enter="up")
    assert e == {"file": "animations/mobile/a.mov", "x": 0, "y": 0, "start_in_output": 1.235, "duration": 2.0, "enter": "up"}


def test_motion_cache_key_changes_with_any_input():
    k = motion_key("badge", "mobile", 3.3, {"value": "@a"})
    assert k == motion_key("badge", "mobile", 3.3, {"value": "@a"})
    assert len({k, motion_key("badge", "mobile", 3.4, {"value": "@a"}), motion_key("badge", "mobile", 3.3, {"value": "@b"}),
                motion_key("stamp", "mobile", 3.3, {"value": "@a"})}) == 4


def test_cached_render_redone_only_when_the_template_changes(tmp_path):
    made = []
    make = lambda o: (made.append(o), o.write_bytes(b"x"))
    out = tmp_path / "end_card_abc.mov"
    cached(out, "<html>v1", make)
    cached(out, "<html>v1", make)
    assert len(made) == 1
    cached(out, "<html>v2", make)   # theme replaced / edited template -> fresh render, same file name
    assert len(made) == 2


def test_screen_crop_keeps_9_16_and_dim_darkens():
    from ratchet.overlays import look
    assert look(None, 0) == ""
    assert look((0, 250, 720), 0) == "crop=720:1280:0:250,"        # zoom: 9:16 window w wide at (x, y)
    assert "colorchannelmixer=rr=0.35:gg=0.35:bb=0.35" in look(None, .35)  # a graphic reads on top


def test_screen_with_me_waits_for_the_base(tmp_path):
    """The corner cutout comes from the final base, so it must not render it before the layout mix."""
    from types import SimpleNamespace
    from ratchet.spec import Version

    def too_early():
        raise AssertionError("base rendered during overlays()")
    spec = SimpleNamespace(EDIT=tmp_path, VERSIONS={"mobile": Version(layout="window")})
    o = Overlays(spec, "mobile", {}, {"item_a": (1.0, 3.0)}, too_early)
    e = o.screen("item_a", "s.mov", [(0, 2)], full=True, me=True)
    assert e["start_in_output"] == 1.0 and len(o.later) == 1


def test_a_line_is_found_by_its_plain_name_and_a_wrong_one_lists_the_real_ones():
    o = object.__new__(Overlays)
    o.beats = {"item_hook": [0.0, 2.0], "item_fear": [2.0, 5.0], "credit": [1.0, 1.5], "total": 5.0}
    assert o.span("fear") == o.span("item_fear") == (2.0, 3.0)
    assert o.span(("hook", "fear")) == (0.0, 5.0)
    with pytest.raises(SystemExit, match="have hook, fear, credit"):
        o.span("feer")
