"""The whole build on real (tiny) footage: spec -> cut -> captions -> finished video -> storyboard."""
import importlib
import json
import subprocess

import numpy as np
import pytest

from ratchet import cli, media, pipeline


def test_build_makes_a_captioned_video_of_only_the_chosen_words(video_folder):
    final = pipeline.build(video_folder, "mobile")
    edl = json.loads((video_folder / "edit" / "edl_mobile.json").read_text())
    assert [r["beat"] for r in edl["ranges"]] == ["hook", "payoff"]
    assert media.probe_duration(final) == pytest.approx(edl["total_duration_s"], abs=0.1)
    assert 2.0 <= edl["total_duration_s"] <= 3.0
    captions = (video_folder / "edit" / "captions_mobile.ass").read_text()
    assert "HELLO" in captions and "WORKS." in captions and "UM" not in captions
    page = (video_folder / "edit" / "storyboard_edl_mobile.html").read_text()
    assert "hook" in page and "payoff" in page


def test_the_command_line_cuts_every_version_without_rendering(video_folder, capsys):
    cli.main(["build", str(video_folder), "--ver", "all", "--until", "cut"])
    out = capsys.readouterr().out
    assert "edl_mobile.json: 2 ranges" in out and "edl_short.json: 1 ranges" in out
    assert not (video_folder / "edit" / "final_mobile.mp4").exists()


def test_a_version_that_is_not_in_the_spec_says_which_are(video_folder):
    with pytest.raises(SystemExit, match="have mobile, short"):
        pipeline.build(video_folder, "x")


def test_an_installed_package_can_add_a_command(tmp_path, monkeypatch, capsys):
    (tmp_path / "my_addon.py").write_text("import sys\n\ndef main():\n    print(sys.argv)\n")
    info = tmp_path / "my_addon-1.dist-info"
    info.mkdir()
    (info / "METADATA").write_text("Name: my-addon\nVersion: 1\n")
    (info / "entry_points.txt").write_text("[ratchet.commands]\nhello = my_addon:main\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    cli.main(["hello", "you"])
    assert capsys.readouterr().out == "['ratchet hello', 'you']\n"


def test_an_unknown_command_lists_the_real_ones():
    with pytest.raises(SystemExit, match="ratchet build"):
        cli.main(["bulid", "x"])


def test_a_vertical_take_keeps_what_is_at_the_eyes(video_folder):
    """A white patch where the eyes are must come out centred on the upper third line."""
    take = video_folder / "footage" / "take.mp4"
    marked = take.with_name("marked.mp4")
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(take), "-vf", "drawbox=c=black:t=fill,drawbox=125:134:20:20:white:t=fill",
                    "-c:v", "libx264", "-c:a", "copy", str(marked)], check=True)
    marked.replace(take)
    (video_folder / "edit" / "faces" / "take.json").write_text(json.dumps([{"t": t / 4, "ex": 0.5, "ey": 0.3} for t in range(20)]))
    base = pipeline.build(video_folder, "mobile", until="base")
    gray = subprocess.run(["ffmpeg", "-v", "error", "-ss", "0.3", "-i", str(base), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                          capture_output=True, check=True).stdout
    rows, cols = np.nonzero(np.frombuffer(gray, np.uint8).reshape(1920, 1080) > 128)
    assert (cols.mean() / 1080, rows.mean() / 1920) == (pytest.approx(0.5, abs=0.02), pytest.approx(1 / 3, abs=0.02))


def test_a_folder_name_can_have_an_apostrophe_and_a_colon(video_folder):
    folder = video_folder.rename(video_folder.with_name("2026-01-02 Don't: quit [now], ok"))
    assert media.probe_duration(pipeline.build(folder, "mobile")) > 2


def test_every_tool_the_command_line_offers_can_run():
    for name in cli.TOOLS.values():
        assert callable(getattr(importlib.import_module(f"ratchet.{name}"), "main", None)), name


def test_your_own_commands_live_in_the_theme(tmp_path, monkeypatch, capsys):
    (tmp_path / "commands").mkdir()
    (tmp_path / "commands" / "hello.py").write_text("import sys\nif __name__ == '__main__':\n    print('hi', sys.argv[1])\n")
    monkeypatch.setattr(cli, "THEME", tmp_path)
    cli.main(["hello", "you"])
    assert capsys.readouterr().out == "hi you\n"
