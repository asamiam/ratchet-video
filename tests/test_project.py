"""New video folders and publishing: nothing is moved or half-copied unless everything needed is there."""
import re
import zipfile

import pytest

from ratchet import project


@pytest.fixture
def videos(tmp_path, monkeypatch):
    monkeypatch.setattr(project, "IN_PROGRESS", tmp_path / "in progress")
    monkeypatch.setattr(project, "PUBLISHED", tmp_path / "published")
    folder = tmp_path / "in progress" / "2026-01-02 Test"
    (folder / "edit").mkdir(parents=True)
    for name in ("final_mobile.mp4", "thumb_mobile.jpg", "copy.md"):
        (folder / "edit" / name).write_text(name)
    return folder


def test_new_makes_the_folder_with_a_script_and_a_starter_edit(tmp_path, monkeypatch):
    monkeypatch.setattr(project, "IN_PROGRESS", tmp_path)
    monkeypatch.setattr("sys.argv", ["ratchet new", "Test", "--date", "2026-01-02"])
    project.main()
    folder = tmp_path / "2026-01-02 Test"
    assert (folder / "script.md").read_text() == "# Test\n" and (folder / "footage").is_dir()
    compile((folder / "edit" / "video.py").read_text(), "video.py", "exec")
    with pytest.raises(SystemExit, match="already exists"):
        project.main()


def test_the_word_file_has_no_brackets(tmp_path):
    (tmp_path / "script.md").write_text("# T\n\n[me, Hook] Read this.\n\n[video] (a cat)\n")
    text = zipfile.ZipFile(project.export_docx(tmp_path)).read("word/document.xml").decode()
    assert "Read this." in text and "Hook" not in text and "[" not in re.sub("<[^>]*>", "", text)


def test_publish_moves_the_folder_and_names_the_files(videos):
    new = project.publish(videos, ["edit/final_mobile.mp4=mobile"], "2026-01-05")
    assert new.name == "2026-01-05 Test" and not videos.exists()
    assert sorted(p.name for p in (new / "publish").iterdir()) == [
        "2026-01-05 Test - copy.md", "2026-01-05 Test - mobile.jpg", "2026-01-05 Test - mobile.mp4"]


def test_publish_with_keep_copies_and_leaves_the_folder(videos):
    project.publish(videos, ["edit/final_mobile.mp4=mobile"], "2026-01-05", keep=True)
    assert videos.exists()


@pytest.mark.parametrize("missing", ["copy.md", "thumb_mobile.jpg"])
def test_publish_refuses_before_copying_anything(videos, missing):
    (videos / "edit" / missing).unlink()
    with pytest.raises(SystemExit):
        project.publish(videos, ["edit/final_mobile.mp4=mobile"], "2026-01-05")
    assert videos.exists() and not list((videos / "publish").iterdir())


def test_a_version_without_its_own_thumbnail_uses_the_vertical_one(videos):
    (videos / "edit" / "final_x.mp4").write_text("x")
    new = project.publish(videos, ["edit/final_x.mp4=X"], "2026-01-05")
    assert (new / "publish" / "2026-01-05 Test - X.jpg").read_text() == "thumb_mobile.jpg"
