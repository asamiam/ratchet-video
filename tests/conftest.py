"""Real, tiny footage: a talking "take" is a tone that is on while a word is said and silent between words."""
import json
import subprocess

import pytest

WORDS = [("Hello", 0.5, 0.9), ("there.", 1.0, 1.5), ("Um", 2.2, 2.4), ("This", 3.0, 3.3), ("works.", 3.4, 4.0)]


@pytest.fixture
def video_folder(tmp_path):
    """A video folder with one 5 s vertical take and its transcript, as after `ratchet transcribe`."""
    folder = tmp_path / "2026-01-02 Test"
    for d in ("footage", "edit/transcripts", "resources", "publish"):
        (folder / d).mkdir(parents=True)
    on = "+".join(f"between(t,{a},{b})" for _, a, b in WORDS)
    subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=s=270x480:r=30:d=5",
                    "-f", "lavfi", "-i", f"aevalsrc='0.4*sin(880*t)*({on})':s=48000:d=5",
                    "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac",
                    str(folder / "footage" / "take.mp4")], check=True)
    words = [{"text": t, "start": a, "end": b, "type": "word", "speaker_id": "speaker_0"} for t, a, b in WORDS]
    (folder / "edit" / "transcripts" / "take.json").write_text(json.dumps({"words": words, "aligned": True}))
    (folder / "edit" / "faces").mkdir()
    (folder / "edit" / "faces" / "take.json").write_text("[]")  # no face in a test card: keeps the detector out
    (folder / "edit" / "video.py").write_text(
        'from ratchet.cut import Take\nfrom ratchet.spec import Version\n'
        'ME = Take("take", "../footage/take.mp4")\n'
        'SCRIPT = [(ME, [(0.5, 1.5)], "hook"), (ME, [(3.0, 4.0)], "payoff")]\n'
        'VERSIONS = {"mobile": Version(), "short": Version(drop={(3.0, 4.0)})}\n')
    return folder
