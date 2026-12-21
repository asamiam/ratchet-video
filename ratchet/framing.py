"""Framing a take for 9:16: eyes centred on the upper third line (vf strings for an EDL range).

`frame` is the size the picture has when the crop runs: media.frame_size(take)."""
from __future__ import annotations

WIDE = (1920, 1080)
OUT = "scale=1080:1920:flags=lanczos,setsar=1"


def vertical_crop(eyes: tuple[float, float], frame: tuple[int, int] = WIDE) -> str:
    """9:16 crop as large as the eye height allows, eyes centred on the upper third line."""
    (ex, ey), (fw, fh) = eyes, frame
    h = min(fh, round(ey * fh * 3), fw * 16 // 9)
    h -= h % 2
    w = round(h * 9 / 16) // 2 * 2
    y = min(max(0, round(ey * fh - h / 3)), fh - h)
    x = min(max(0, round(ex * fw - w / 2)), fw - w)
    return f"crop={w}:{h}:{x}:{y},{OUT}"


def phone_crop(eyes: tuple[float, float], frame: tuple[int, int] = WIDE, w: int = 780) -> str:
    """Face + held-up phone: a w-px slice (face left, phone right) fit to the width over a blurred fill,
    eyes on the upper third line (9:16 can't fit both at full height)."""
    (ex, ey), (fw, fh) = eyes, frame
    x = min(max(0, round(ex * fw - 180)), fw - w)
    tall = round(fh * 1080 / w)
    y = max(0, round(1920 / 3 - ey * tall))
    return (f"crop={w}:{fh}:{x}:0,split[f][b];[b]scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,"
            f"boxblur=40:2,eq=brightness=-0.06[bg];[f]scale=1080:{tall}:flags=lanczos[fg];[bg][fg]overlay=0:{y},setsar=1")
