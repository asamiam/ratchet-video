import json
import os
import tempfile
import unittest
from pathlib import Path


from ratchet import captions, media
from ratchet.captions import build, snap, words_for_range


def w(text, start, end):
    return {"type": "word", "text": text, "start": start, "end": end}


# Scribe word timings of a real take: "90% of what a web agent does is completely wasted. We fix this."
TAKE = [
    w("90%", 2.64, 3.04), w("of", 3.06, 3.14), w("what", 3.16, 3.26), w("a", 3.30, 3.34),
    w("web", 3.36, 3.50), w("agent", 3.54, 3.82), w("does", 3.86, 4.14), w("is", 4.48, 4.56),
    w("completely", 4.58, 4.90), w("wasted.", 4.94, 5.34), w("We", 6.08, 6.18), w("fix", 6.24, 6.42),
    w("this.", 6.48, 6.70),
]


def texts(chunks):
    return [" ".join(x["text"] for x in c) for c in chunks]


class ChunkWordsTests(unittest.TestCase):
    def test_real_take(self):
        self.assertEqual(
            texts(captions.chunk_words(TAKE)),
            ["90% of", "what a web", "agent does", "is completely", "wasted.", "We fix this."],
        )

    def test_pause_splits_across_words(self):
        # the old fixed pairs produced "does is" across a 0.34 s pause
        chunks = texts(captions.chunk_words(TAKE))
        self.assertNotIn("does is", [c.lower() for c in chunks])

    def test_no_multiword_cue_flashes(self):
        for c in captions.chunk_words(TAKE):
            # only the word cap may leave a multi-word cue under the minimum (very fast speech)
            if len(c) > 1 and len(c) < captions.CHUNK_MAX_WORDS:
                self.assertGreaterEqual(c[-1]["end"] - c[0]["start"], captions.CHUNK_MIN_S, texts([c]))

    def test_punctuation_still_breaks(self):
        self.assertEqual(texts(captions.chunk_words([w("Hi,", 0, 0.1), w("there", 0.12, 0.2)])), ["Hi,", "there"])

    def test_caps_at_max_words(self):
        fast = [w(f"w{i}", i * 0.05, i * 0.05 + 0.04) for i in range(7)]
        self.assertTrue(all(len(c) <= captions.CHUNK_MAX_WORDS for c in captions.chunk_words(fast)))

    def test_skips_empty_words(self):
        self.assertEqual(texts(captions.chunk_words([w(" ", 0, 0.1), w("ok", 0.1, 0.5)])), ["ok"])


class BuildMasterSrtTests(unittest.TestCase):
    def test_output_timeline_cues(self):
        with tempfile.TemporaryDirectory() as d:
            edit = Path(d)
            (edit / "transcripts").mkdir()
            (edit / "transcripts" / "C0103.json").write_text(json.dumps({"words": TAKE}))
            edl = {"sources": {"C0103": "C0103.mp4"}, "ranges": [{"source": "C0103", "start": 2.55, "end": 6.8}]}
            out = edit / "master.srt"
            captions.build_master_srt(edl, edit, out)
            cues = [b.splitlines() for b in out.read_text().strip().split("\n\n")]
            self.assertEqual([c[2] for c in cues], ["90% OF", "WHAT A WEB", "AGENT DOES", "IS COMPLETELY", "WASTED.", "WE FIX THIS."])
            self.assertEqual(cues[0][1], "00:00:00,090 --> 00:00:00,590")


class SubtitlesPathTests(unittest.TestCase):
    def test_relative_to_edl_dir(self):
        with tempfile.TemporaryDirectory() as d:
            edit = Path(d)
            (edit / "master.srt").write_text("")
            self.assertEqual(media.resolve_subtitles_path("master.srt", edit), (edit / "master.srt").resolve())

    def test_falls_back_to_cwd(self):
        # EDL in edit/ that says "edit/master.srt" (path written from the project root)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "edit").mkdir()
            (root / "edit" / "master.srt").write_text("")
            cwd = os.getcwd()
            try:
                os.chdir(root)
                got = media.resolve_subtitles_path("edit/master.srt", root / "edit")
            finally:
                os.chdir(cwd)
            self.assertEqual(got.resolve(), (root / "edit" / "master.srt").resolve())

    def test_missing_is_an_error(self):
        with tempfile.TemporaryDirectory() as d:
            with self.assertRaises(SystemExit) as e:
                media.resolve_subtitles_path("nope.srt", Path(d))
            self.assertIn("--no-subtitles", str(e.exception))





def test_ass_words_snap_and_timeline():
    ws = [{"type": "word", "text": "50", "start": 1.0, "end": 1.2}, {"type": "word", "text": "%", "start": 1.2, "end": 1.3},
          {"type": "word", "text": "In", "start": 2.0, "end": 2.1}]
    got = words_for_range(ws, "A", 0, 5, {"A@2.00": "Can"})
    assert [w["text"] for w in got] == ["50%", "Can"], got
    aligned = [{"type": "word", "text": "Quentin", "start": 94.279, "end": 94.9, "asr_start": 94.15}]
    assert [w["text"] for w in words_for_range(aligned, "A", 90, 95, {"A@94.28": "Qwen"})] == ["Qwen"]
    # word stretched into silence 1.0-1.3 snaps to speech onset 1.3; end in silence pulls back
    import numpy as np
    db = np.full(400, -80.0)
    db[130:250] = -20  # speech 1.3-2.5s
    sn = snap([{"start": 1.0, "end": 1.6}, {"start": 2.0, "end": 2.9}], db, -60)
    assert (sn[0]["start"], sn[0]["end"], sn[1]["end"]) == (1.3, 1.6, 2.5), sn
    late = snap([{"start": 1.55, "end": 1.9}], db, -60)  # ASR start 0.25s after the real onset 1.3
    assert abs(late[0]["start"] - 1.3) < 1e-9, late
    early = snap([{"start": 0.7, "end": 1.1}], db, -60)  # whole word placed in the preceding pause
    assert early[0]["start"] == 1.3 and early[0]["end"] >= 1.4, early
    two = snap([{"start": 0.7, "end": 1.0}, {"start": 1.0, "end": 1.25}], db, -60)  # both in the pause
    assert two[1]["start"] > two[0]["start"], two
    edl = {"ranges": [{"source": "X", "start": 10, "end": 14, "speed": 2}]}
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        (Path(td) / "transcripts").mkdir()
        (Path(td) / "transcripts" / "X.json").write_text(json.dumps({"words": [
            {"type": "word", "text": w, "start": 10 + i * 0.2, "end": 10.15 + i * 0.2} for i, w in enumerate("a b c d e f".split())]}))
        ev = build({"ranges": [{"source": "X", "start": 10, "end": 12}]}, Path(td), rate="30")
        assert all(ev[i][1] <= ev[i + 1][0] for i in range(len(ev) - 1)), ev  # no overlap
    # 3 sped-up ranges of 0.52s source @2x = 0.26s -> 8 frames = 0.2667s each; 2nd/3rd offsets follow the frames
    from ratchet.timeline import out_len as ol
    assert abs(sum(ol({"start": 0, "end": 0.52, "speed": 2}, "30") for _ in range(3)) - 0.8) < 1e-9
    assert build(edl, Path("/nonexistent"), rate="30") == []  # no transcript -> no events, no crash


def test_captions_over_a_light_screen_go_dark():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        (Path(td) / "transcripts").mkdir()
        (Path(td) / "transcripts" / "X.json").write_text(json.dumps({"words": [
            {"type": "word", "text": w, "start": i * 1.0, "end": i * 1.0 + 0.3} for i, w in enumerate("a b c d".split())]}))
        edl = {"ranges": [{"source": "X", "start": 0, "end": 4}], "overlays": [{"start_in_output": 2.0, "duration": 2.0, "light": True}]}
        ev = build(edl, Path(td), rate="30")
        dark = [t for s, e, t in ev if captions.GREY in t]
        assert dark and all(s >= 2.0 for s, e, t in ev if captions.GREY in t) and any(s < 2.0 for s, e, t in ev)
