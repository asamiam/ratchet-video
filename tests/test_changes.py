"""Edits made on the dashboard: laid over the spec, never written into it."""
import json
import shutil

import pytest

from ratchet import changes, media, pipeline
from ratchet.changes import arrange
from ratchet.spec import build, load


def test_the_saved_order_wins_and_a_line_added_to_the_spec_later_lands_after_its_neighbour():
    assert arrange(["a", "b", "c"], ["c", "a", "b"], []) == ["c", "a", "b"]
    assert arrange(["a", "b", "c"], ["c", "a"], ["b"]) == ["c", "a"]
    assert arrange(["a", "new", "b"], ["b", "a"], []) == ["b", "a", "new"]
    assert arrange(["new", "a"], ["a", "deleted from the spec"], []) == ["new", "a"]


@pytest.mark.parametrize("bad", [{"spec": 1}, {"order": "hook"}, {"trim": {"hook": [1, 2]}},
                                 {"notes": {"hook": 3}}, {"reused": {"r": {"video": "x", "ranges": []}}}, [1]])
def test_malformed_edits_are_refused_before_they_are_saved(tmp_path, bad):
    with pytest.raises(ValueError):
        changes.save(tmp_path, "mobile", bad)
    assert not list(tmp_path.iterdir())


def test_a_version_name_cannot_leave_the_edit_folder(tmp_path):
    with pytest.raises(ValueError):
        changes.save(tmp_path, "../x", {"notes": {"": "hi"}})


def test_notes_alone_leave_the_cut_exactly_as_the_spec_says(video_folder):
    spec = load(video_folder)
    assert build(spec, "mobile", {"notes": {"hook": "slower"}}) == build(spec, "mobile")


def test_moving_and_removing_lines(video_folder):
    spec = load(video_folder)
    edl, beats = build(spec, "mobile", {"order": ["payoff", "hook"]})
    assert [r["beat"] for r in edl["ranges"]] == ["payoff", "hook"]
    assert beats["item_payoff"][0] == 0
    edl, _ = build(spec, "mobile", {"removed": ["hook"]})
    assert [r["beat"] for r in edl["ranges"]] == ["payoff"] and edl["gone"] == ["hook"]
    with pytest.raises(ValueError, match="every line"):
        build(spec, "mobile", {"removed": ["hook", "payoff"]})


def test_a_graphic_goes_with_its_line_and_a_reused_line_brings_its_captions(video_folder, monkeypatch):
    """The real build: "hook" removed with its anchor and graphic, a line of another video added."""
    other = video_folder.with_name("2026-01-01 Other")
    shutil.copytree(video_folder, other)
    pipeline.cut(other, "mobile")
    spec = video_folder / "edit" / "video.py"
    spec.write_text(spec.read_text() + 'ANCHORS = {"greeting": (ME, 0.5, 1.5)}\n'
                    'def overlays(o):\n    o.cues("hook", ["Hello"])\n'
                    '    return [o.motion("tag", "item_hook", {}), o.motion("tag", "greeting", {}), o.header(("hook", "payoff"), "a", "b")]\n')
    taken = [r for r in json.loads((other / "edit" / "edl_mobile.json").read_text())["ranges"] if r["beat"] == "hook"]
    changes.save(video_folder / "edit", "mobile", {"removed": ["hook"], "order": ["reuse_1", "payoff"],
                                                   "reused": {"reuse_1": {"video": "Other", "ranges": taken}}})
    monkeypatch.setattr(pipeline, "edit_of", lambda name: other / "edit" if name == "Other" else None)
    before = spec.read_text()
    final = pipeline.build(video_folder, "mobile")
    edl = json.loads((video_folder / "edit" / "edl_mobile.json").read_text())
    assert edl["overlays"] == [] and edl["gone"] == ["greeting", "hook"]
    assert [r["beat"] for r in edl["ranges"]] == ["reuse_1", "payoff"]
    assert media.probe_duration(final) == pytest.approx(edl["total_duration_s"], abs=0.1)
    captions = (video_folder / "edit" / "captions_mobile.ass").read_text()
    assert "HELLO" in captions and "WORKS." in captions
    assert spec.read_text() == before


def test_a_reused_video_that_is_gone_says_so(video_folder, monkeypatch):
    gone = {"video": "Gone", "ranges": [{"source": "take", "start": 0, "end": 1}]}
    changes.save(video_folder / "edit", "mobile", {"order": ["r"], "reused": {"r": gone}})
    monkeypatch.setattr(pipeline, "edit_of", lambda name: None)
    with pytest.raises(SystemExit, match="no video called 'Gone'"):
        pipeline.cut(video_folder, "mobile")
