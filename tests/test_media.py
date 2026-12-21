import json
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

import pytest

from ratchet import media


class PortraitDetectionTests(unittest.TestCase):
    def _is_portrait(self, stream: dict) -> bool:
        result = subprocess.CompletedProcess(
            [], 0, stdout=json.dumps({"streams": [stream]}), stderr=""
        )
        with patch.object(media.subprocess, "run", return_value=result) as run:
            portrait = media.is_portrait_source(Path("source.mp4"))
        cmd = run.call_args.args[0]
        show_entries = cmd[cmd.index("-show_entries") + 1]
        self.assertIn("stream_side_data=rotation", show_entries)
        self.assertNotIn("stream_tags=rotate", show_entries)
        return portrait

    def test_native_portrait_dimensions(self):
        self.assertTrue(self._is_portrait({"width": 1080, "height": 1920}))

    def test_native_landscape_dimensions(self):
        self.assertFalse(self._is_portrait({"width": 1920, "height": 1080}))

    def test_side_data_rotation_turns_coded_landscape_into_portrait(self):
        stream = {
            "width": 1920,
            "height": 1080,
            "side_data_list": [{"rotation": -90}],
        }
        self.assertTrue(self._is_portrait(stream))

    def test_plain_rotation_tag_without_side_data_is_ignored(self):
        stream = {"width": 1920, "height": 1080, "tags": {"rotate": "270"}}
        self.assertFalse(self._is_portrait(stream))

    def test_rotation_can_turn_coded_portrait_into_landscape(self):
        stream = {
            "width": 1080,
            "height": 1920,
            "side_data_list": [{"rotation": 90}],
        }
        self.assertFalse(self._is_portrait(stream))

    def test_invalid_probe_output_falls_back_to_landscape(self):
        result = subprocess.CompletedProcess([], 0, stdout="not json", stderr="")
        with patch.object(media.subprocess, "run", return_value=result):
            self.assertFalse(media.is_portrait_source(Path("source.mp4")))



def test_speech_audio_is_16k_mono(video_folder):
    sound = media.speech_audio(video_folder / "footage" / "take.mp4")
    assert len(sound) == pytest.approx(5 * 16000, abs=1600)
    assert abs(sound[int(0.7 * 16000):int(0.8 * 16000)]).max() > 0.2 > 0.02 > abs(sound[int(2.6 * 16000):int(2.8 * 16000)]).max()
