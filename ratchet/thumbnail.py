"""Brand thumbnails from a per-video spec: edit/thumb.json -> edit/thumb_desktop.jpg (1280x720) + thumb_mobile.jpg (1080x1920).

At a glance: big 2-4 word headline, 1-2 images of what the video is about, a cutout of the speaker.
Theme colours (bg grid + glow, *word* = highlight, accent rim on everything) and font_file from theme.toml.

edit/thumb.json (paths relative to edit/; a video path takes @<seconds> for a frame):
  {"title": "I QUIT\\n*COFFEE*?",
   "face": "matted/base_desktop_alpha.mov@4.5",          # ratchet matte output (alpha), or any frame
   "images": [{"src": "../footage/kitchen.mov@1.0", "crop": [x0, y0, x1, y1]}, ...],   # 1-2, crop optional
   "face_crop": [x0, y0, x1, y1],                         # optional, on the face frame
   "badge": "DAY 30"}                                   # optional
Usage: python -m ratchet.thumbnail "<project or edit dir>"
ratchet publish copies thumb_<ver>.jpg next to each final_<ver>.mp4 and refuses without it.
"""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import theme

BG, GRID, GLOW = theme.rgb("bg"), theme.rgb("grid"), theme.rgb("glow")
ACCENT, HIGHLIGHT, TEXT = theme.rgb("accent"), theme.rgb("highlight"), theme.rgb("text")


def font(size: int) -> ImageFont.FreeTypeFont:
    t = theme.get()
    if Path(t["font_file"]).exists():
        return ImageFont.truetype(t["font_file"], size, index=t.get("font_index", 0))
    return ImageFont.load_default(size)  # ponytail: no font_file on this machine -> Pillow's bundled font


# per format: headline box, image slots (x, y, w, h, tilt), face (height, right edge, bottom), badge anchor (image idx)
LAYOUT = {
    "desktop": {"size": (1280, 720), "title": (48, 34, 700, 290),
                "slots": [(50, 320, 330, 330, -4), (330, 360, 300, 290, 3)], "face": (650, 1300, 720)},
    "mobile": {"size": (1080, 1920), "title": (60, 130, 1020, 560),
               "slots": [(40, 600, 520, 600, -4), (530, 640, 510, 560, 3)], "face": (760, 1110, 1920)},
}


def frame(spec: str, root: Path) -> Image.Image:
    """'file.png' or 'video@t' -> RGBA image (alpha kept for ProRes 4444 mattes)."""
    path, _, t = spec.partition("@")
    p = (root / path).resolve()
    if not t:
        return Image.open(p).convert("RGBA")
    with tempfile.TemporaryDirectory() as d:
        out = Path(d) / "f.png"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", t, "-i", str(p), "-frames:v", "1",
                        "-pix_fmt", "rgba", str(out)], check=True)
        return Image.open(out).convert("RGBA").copy()


def background(w: int, h: int) -> Image.Image:
    im = Image.new("RGB", (w, h), BG)
    d = ImageDraw.Draw(im)
    for x in range(0, w, 64):
        d.line([(x, 0), (x, h)], fill=GRID)
    for y in range(0, h, 64):
        d.line([(0, y), (w, y)], fill=GRID)
    glow = Image.new("L", (w, h), 0)
    r = max(w, h) * 0.45
    ImageDraw.Draw(glow).ellipse([w * 0.7 - r, h * 0.45 - r, w * 0.7 + r, h * 0.45 + r], fill=110)
    glow = glow.filter(ImageFilter.GaussianBlur(r * 0.45))
    return Image.composite(Image.new("RGB", (w, h), GLOW), im, glow).convert("RGBA")


def cover(img: Image.Image, w: int, h: int) -> Image.Image:
    k = max(w / img.width, h / img.height)
    img = img.resize((round(img.width * k), round(img.height * k)), Image.LANCZOS)
    x, y = (img.width - w) // 2, (img.height - h) // 2
    return img.crop((x, y, x + w, y + h))


def card(img: Image.Image, w: int, h: int, tilt: float) -> Image.Image:
    """Rounded, accent-rimmed, shadowed, tilted photo card (RGBA, padded)."""
    pad, rad = 40, 26
    c = cover(img.convert("RGB"), w, h)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, w - 1, h - 1], rad, fill=255)
    out = Image.new("RGBA", (w + 2 * pad, h + 2 * pad), (0, 0, 0, 0))
    sh = Image.new("RGBA", out.size, (0, 0, 0, 0))
    ImageDraw.Draw(sh).rounded_rectangle([pad, pad + 14, pad + w, pad + h + 14], rad, fill=(0, 0, 0, 190))
    out = Image.alpha_composite(out, sh.filter(ImageFilter.GaussianBlur(18)))
    out.paste(c, (pad, pad), mask)
    ImageDraw.Draw(out).rounded_rectangle([pad - 3, pad - 3, pad + w + 2, pad + h + 2], rad + 3, outline=(*ACCENT, 255), width=6)
    return out.rotate(tilt, Image.BICUBIC, expand=True)


def cutout(img: Image.Image, height: int) -> Image.Image:
    """Crop to the matte, scale, add a text + accent coloured outline so it pops off the background."""
    bbox = img.getchannel("A").point(lambda v: 255 if v > 40 else 0).getbbox() or (0, 0, img.width, img.height)
    img = img.crop(bbox)
    img = img.resize((round(img.width * height / img.height), height), Image.LANCZOS)
    pad = 24
    big = Image.new("RGBA", (img.width + 2 * pad, img.height + pad), (0, 0, 0, 0))
    big.paste(img, (pad, pad))
    a = big.getchannel("A")
    rim1, rim2 = a.filter(ImageFilter.MaxFilter(9)), a.filter(ImageFilter.MaxFilter(17))
    out = Image.new("RGBA", big.size, (0, 0, 0, 0))
    out.paste((*ACCENT, 255), (0, 0), rim2.filter(ImageFilter.GaussianBlur(3)))
    out.paste((*TEXT, 255), (0, 0), rim1)
    return Image.alpha_composite(out, big)


def headline(im: Image.Image, text: str, box: tuple[int, int, int, int]) -> None:
    """The theme's font as large as fits the box; *word* in the highlight colour; thick dark stroke for any background."""
    x0, y0, x1, y1 = box
    lines = [ln.split() for ln in text.upper().split("\n")]
    d = ImageDraw.Draw(im)
    for size in range(260, 30, -4):
        f = font(size)
        gap, lh = size * 0.22, size * 0.98
        widths = [sum(d.textlength(w.replace("*", ""), font=f) for w in ln) + gap * (len(ln) - 1) for ln in lines]
        if max(widths) <= x1 - x0 and lh * len(lines) <= y1 - y0:
            break
    y = y0
    for ln in lines:
        x = x0
        for w in ln:
            word, accent = w.replace("*", ""), w.startswith("*")
            d.text((x, y), word, font=f, fill=HIGHLIGHT if accent else TEXT,
                   stroke_width=max(4, size // 14), stroke_fill=BG)
            x += d.textlength(word, font=f) + gap
        y += lh


def badge(im: Image.Image, text: str, x: int, y: int, scale: float) -> None:
    d = ImageDraw.Draw(im)
    while True:  # shrink a long badge until it fits the frame width
        f = font(round(64 * scale))
        left, t, r, b = d.textbbox((0, 0), text, font=f)
        if r - left + 2 * round(26 * scale) <= im.width - 48 or scale < 0.3:
            break
        scale *= 0.95
    px, py = round(26 * scale), round(14 * scale)
    x = min(max(x, 24), im.width - 24 - (r - left + 2 * px))  # stay inside the frame (anchor can sit near an edge)
    d.rounded_rectangle([x, y, x + r - left + 2 * px, y + b - t + 2 * py], round(18 * scale), fill=ACCENT,
                        outline=TEXT, width=max(3, round(4 * scale)))
    d.text((x + px - left, y + py - t), text, font=f, fill=BG)


def render(spec: dict, root: Path, ver: str) -> Image.Image:
    L = LAYOUT[ver]
    w, h = L["size"]
    im = background(w, h)
    imgs = spec.get("images", [])[:2]
    slots = L["slots"] if len(imgs) == 2 else [L["slots"][0][:2] + (L["slots"][0][2] + 160, L["slots"][0][3], -3)]
    last = None
    for s, (x, y, sw, sh, tilt) in zip(imgs, slots, strict=False):
        src = frame(s["src"], root)
        if s.get("crop"):
            src = src.crop(tuple(s["crop"]))
        c = card(src, sw, sh, tilt)
        im.alpha_composite(c, (x - 40, y - 40))
        last = (x, y, sw, sh)
    fh, right, bottom = L["face"]
    if spec.get("face"):
        fr = frame(spec["face"], root)
        if spec.get("face_crop"):  # keep the matte's ragged frame edges out
            fr = fr.crop(tuple(spec["face_crop"]))
        f = cutout(fr, fh)
        im.alpha_composite(f, (right - f.width, bottom - f.height))
    headline(im, spec["title"], L["title"])
    if spec.get("badge") and last:
        x, y, sw, sh = last
        badge(im, spec["badge"], x - (40 if ver == "desktop" else 90), y + sh - 20, 0.9 if ver == "desktop" else 1.4)
    return im.convert("RGB")


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    p = Path(sys.argv[1]).resolve()
    edit = p if p.name == "edit" else p / "edit"
    spec = json.loads((edit / "thumb.json").read_text())
    for ver in LAYOUT:
        out = edit / f"thumb_{ver}.jpg"
        render(spec, edit, ver).save(out, quality=92)
        print(out)


if __name__ == "__main__":
    main()
