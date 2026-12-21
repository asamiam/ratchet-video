"""9:16 framing of a 16:9 take: eyes centred on the upper third line."""
import re

import pytest

from ratchet.framing import phone_crop, vertical_crop


def crop(vf):
    return tuple(map(int, re.match(r"crop=(\d+):(\d+):(\d+):(\d+)", vf).groups()))


def test_vertical_crop_puts_eyes_on_the_third_line_centred():
    w, h, x, y = crop(vertical_crop((0.5, 0.3)))
    assert w / h == pytest.approx(9 / 16, abs=0.01)
    assert (0.3 * 1080 - y) / h == pytest.approx(1 / 3, abs=0.01)
    assert (0.5 * 1920 - x) / w == pytest.approx(0.5, abs=0.01)
    assert vertical_crop((0.5, 0.3)).endswith("scale=1080:1920:flags=lanczos,setsar=1")


def test_vertical_crop_stays_inside_the_frame():
    for eyes in [(0.02, 0.2), (0.98, 0.45), (0.5, 0.9)]:
        w, h, x, y = crop(vertical_crop(eyes))
        assert x >= 0 and x + w <= 1920 and y >= 0 and y + h <= 1080


def test_phone_crop_keeps_face_and_phone_over_blurred_fill():
    vf = phone_crop((0.47, 0.35))
    assert vf.startswith("crop=780:1080:") and "boxblur" in vf and vf.endswith("setsar=1")


def test_a_vertical_take_is_cropped_inside_its_own_frame():
    w, h, x, y = crop(vertical_crop((0.4, 0.3), (1080, 1920)))
    assert w / h == pytest.approx(9 / 16, abs=0.01)
    assert x >= 0 and x + w <= 1080 and y >= 0 and y + h <= 1920
    assert (0.3 * 1920 - y) / h == pytest.approx(1 / 3, abs=0.01)


def test_a_frame_narrower_than_9_16_never_gets_a_crop_wider_than_itself():
    w, h, x, y = crop(vertical_crop((0.5, 0.5), (886, 1920)))
    assert w <= 886 and h <= 1920 and w / h == pytest.approx(9 / 16, abs=0.01)
