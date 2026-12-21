"""Pictures made from real footage: the filmstrip, HDR conversion, thumbnails."""
import json
import subprocess

from PIL import Image

from ratchet import grade, media, thumbnail, timeline_view


def test_filmstrip_png(video_folder, monkeypatch):
    monkeypatch.setattr("sys.argv", ["ratchet view", str(video_folder / "footage" / "take.mp4"), "0", "4", "--n-frames", "4"])
    timeline_view.main()
    with Image.open(video_folder / "edit" / "verify" / "take_0.00-4.00.png") as im:
        assert im.size == (1920, 540)


def test_silences_between_words():
    words = [{"start": 1.0, "end": 1.5, "type": "word"}, {"start": 1.6, "end": 2.0, "type": "word"}]
    assert timeline_view.find_silences(words, 0.0, 2.5) == [(0.0, 1.0), (2.0, 2.5)]


def test_hdr_footage_becomes_normal_video_with_white_still_white(tmp_path):
    hdr, sdr = tmp_path / "hdr.mov", tmp_path / "sdr.mp4"
    tags = ["-color_primaries", "bt2020", "-color_trc", "arib-std-b67", "-colorspace", "bt2020nc"]
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=white:s=64x64:d=0.2:r=10", "-vf",
                    "format=yuv420p10le,setparams=color_primaries=bt2020:color_trc=arib-std-b67:colorspace=bt2020nc",
                    "-c:v", "libx265", "-x265-params", "log-level=error", *tags, str(hdr)], check=True)
    assert media.is_hdr_source(hdr) is True
    subprocess.run(["ffmpeg", "-v", "error", "-i", str(hdr), "-vf", media.TONEMAP_CHAIN, "-frames:v", "1", str(sdr)], check=True)
    assert media.is_hdr_source(sdr) is False
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(sdr), "-frames:v", "1", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    assert min(raw) >= 245


def test_auto_grade_lifts_a_dark_flat_clip_and_leaves_a_good_one_nearly_alone():
    assert grade.correction({"y_mean": 0.30, "y_std": 0.125, "sat_mean": 0.1}) == "eq=contrast=1.080:gamma=1.100:saturation=1.040"
    assert grade.correction({"y_mean": 0.50, "y_std": 0.20, "sat_mean": 0.25}) == "eq=contrast=1.030:saturation=0.980"


def test_thumbnails_come_in_both_sizes(tmp_path, monkeypatch):
    edit = tmp_path / "edit"
    edit.mkdir()
    Image.new("RGB", (300, 300), "red").save(edit / "pic.png")
    (edit / "thumb.json").write_text(json.dumps({"title": "BIG *IDEA*", "images": [{"src": "pic.png"}], "face": "pic.png", "badge": "new"}))
    monkeypatch.setattr("sys.argv", ["ratchet thumbnail", str(tmp_path)])
    thumbnail.main()
    sizes = {p.name: Image.open(p).size for p in edit.glob("*.jpg")}
    assert sizes == {"thumb_desktop.jpg": (1280, 720), "thumb_mobile.jpg": (1080, 1920)}
