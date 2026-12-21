"""Filmstrip + waveform composite PNG for a time range of a video.

The only visual drill-down tool. Given a video and a [start, end] range,
extracts N evenly spaced frames via ffmpeg, composites them into a
horizontal filmstrip, and renders a waveform ribbon below with word
labels overlaid from the transcript (if available) and silence gaps
shaded.

Use this at decision points — ambiguous pauses, retake disambiguation,
cut-point sanity checks. Do NOT call it in a scan loop over every
utterance; it's an on-demand drill-down, not a background index.

Usage:
    python -m ratchet.timeline_view <video> <start> <end>
    python -m ratchet.timeline_view <video> <start> <end> -o out.png
    python -m ratchet.timeline_view <video> <start> <end> --n-frames 12
    python -m ratchet.timeline_view <video> <start> <end> --transcript <path>
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .paths import edit_dir
from .words import timed_in


# -------- Frame extraction ---------------------------------------------------


def extract_frames(video: Path, start: float, end: float, n: int, dest_dir: Path) -> list[Path]:
    """Extract N frames evenly spaced across [start, end]. Returns paths in order."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    times = [(start + end) / 2] if n <= 1 else [start + i * (end - start) / (n - 1) for i in range(n)]

    paths: list[Path] = []
    for i, t in enumerate(times):
        out = dest_dir / f"f_{i:03d}.jpg"
        cmd = [
            "ffmpeg", "-y",
            "-ss", f"{t:.3f}",
            "-i", str(video),
            "-frames:v", "1",
            "-q:v", "4",
            "-vf", "scale=320:-2",
            str(out),
        ]
        subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        paths.append(out)
    return paths


# -------- Audio envelope --------------------------------------------------


def compute_envelope(video: Path, start: float, end: float, samples: int = 2000) -> np.ndarray:
    """Extract the audio segment and return an RMS envelope of length `samples`.

    Uses ffmpeg to dump mono 16kHz PCM to a temp wav, then computes a
    windowed RMS. Falls back gracefully if the source has no audio.
    """
    with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
        wav = Path(f.name)
    try:
        cmd = [
            "ffmpeg", "-y",
            "-ss", f"{start:.3f}",
            "-i", str(video),
            "-t", f"{(end - start):.3f}",
            "-vn", "-ac", "1", "-ar", "16000", "-c:a", "pcm_s16le",
            str(wav),
        ]
        r = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if r.returncode != 0 or not wav.exists() or wav.stat().st_size == 0:
            return np.zeros(samples)

        with wave.open(str(wav), "rb") as w:
            frames = w.readframes(w.getnframes())
        pcm = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
        if pcm.size == 0:
            return np.zeros(samples)

        # Windowed RMS → envelope of length `samples`
        n = pcm.size
        window = max(1, n // samples)
        usable = (n // window) * window
        reshaped = pcm[:usable].reshape(-1, window)
        env = np.sqrt(np.mean(reshaped ** 2, axis=1))
        if env.size < samples:
            env = np.pad(env, (0, samples - env.size))
        elif env.size > samples:
            env = env[:samples]
        # Normalize to [0, 1]
        if env.max() > 0:
            env = env / env.max()
        return env
    finally:
        wav.unlink(missing_ok=True)


# -------- Transcript word overlays ------------------------------------------


def find_silences(words: list[dict], start: float, end: float, threshold: float = 0.4) -> list[tuple[float, float]]:
    """Find gaps >= threshold seconds inside [start, end] between kept tokens."""
    gaps: list[tuple[float, float]] = []
    prev_end = start
    for w in words:
        if w.get("type") == "spacing":
            continue
        ws = max(start, w.get("start", start))
        if ws - prev_end >= threshold:
            gaps.append((prev_end, ws))
        prev_end = max(prev_end, w.get("end", ws))
    if end - prev_end >= threshold:
        gaps.append((prev_end, end))
    return gaps


# -------- Font loading -------------------------------------------------------


FONT_CANDIDATES = [
    "/System/Library/Fonts/Menlo.ttc",
    "/System/Library/Fonts/Helvetica.ttc",
    "/System/Library/Fonts/SFNSMono.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
]


def load_font(size: int) -> ImageFont.ImageFont:
    for fp in FONT_CANDIDATES:
        if Path(fp).exists():
            return ImageFont.truetype(fp, size)
    return ImageFont.load_default()


# -------- Composite ----------------------------------------------------------


BG = (18, 18, 22)
FG = (235, 235, 235)
DIM = (110, 110, 120)
ACCENT = (255, 140, 60)
SILENCE = (50, 80, 120, 120)  # muted blue, semi-transparent
WAVE = (140, 180, 255)


MARGIN, GAP = 50, 4
FRAME_H, STRIP_Y = 180, 50
WAVE_Y, WAVE_H = STRIP_Y + FRAME_H + 20, 220
LABEL_Y = WAVE_Y + WAVE_H + 10
SILENCE_S = 0.4       # a gap this long is shaded
WORD_MIN_S = 0.05     # shorter words get no label
LABEL_STEP = 28       # px between word labels, so they stay readable


@dataclass(frozen=True)
class Axis:
    """Maps source seconds start..end onto pixels x0..x0+span."""
    start: float
    end: float
    x0: int
    span: int

    def x(self, t: float) -> int:
        return int(self.x0 + (t - self.start) / max(1e-6, self.end - self.start) * self.span)


def paste_filmstrip(canvas: Image.Image, frames: list[Image.Image], width: int) -> int:
    """Frames side by side, shrunk together if they don't fit `width`. Returns the width drawn."""
    total = sum(f.width for f in frames) + (len(frames) - 1) * GAP
    scale = min(1.0, width / total)
    gap = GAP if scale == 1 else max(2, int(GAP * scale))
    h = int(FRAME_H * scale)
    x = MARGIN
    for f in frames:
        f = f if scale == 1 else f.resize((int(f.width * scale), h), Image.LANCZOS)
        canvas.paste(f, (x, STRIP_Y + (FRAME_H - h) // 2))
        x += f.width + gap
    return x - MARGIN


def draw_waveform(draw: ImageDraw.ImageDraw, axis: Axis, env: np.ndarray) -> None:
    mid, amp = WAVE_Y + WAVE_H // 2, WAVE_H // 2 - 8
    xs = [axis.x0 + int(i * axis.span / max(1, len(env) - 1)) for i in range(len(env))]
    top = [(x, mid - int(v * amp)) for x, v in zip(xs, env, strict=True)]
    bottom = [(x, mid + int(v * amp)) for x, v in zip(xs, env, strict=True)]
    draw.line(top, fill=WAVE, width=1, joint="curve")
    draw.line(bottom, fill=WAVE, width=1, joint="curve")
    draw.polygon(top + bottom[::-1], fill=(*WAVE, 60))


def draw_words(draw: ImageDraw.ImageDraw, axis: Axis, words: list[dict], font) -> None:
    """Word labels above the waveform, skipping any that would land on the one before."""
    last = -9999
    for w in words:
        text = (w.get("text") or "").strip()
        cx = (axis.x(w["start"]) + axis.x(w["end"])) // 2
        if not text or w["end"] - w["start"] < WORD_MIN_S or cx - last < LABEL_STEP:
            continue
        draw.line((cx, WAVE_Y - 4, cx, WAVE_Y), fill=DIM, width=1)
        draw.text((cx + 2, WAVE_Y - 18), text, fill=FG, font=font)
        last = cx


def draw_ruler(draw: ImageDraw.ImageDraw, axis: Axis, font, ticks: int = 6) -> None:
    y = WAVE_Y + WAVE_H + 2
    for i in range(ticks + 1):
        t = axis.start + i / ticks * (axis.end - axis.start)
        x = axis.x0 + int(i / ticks * axis.span)
        draw.line((x, y, x, y + 6), fill=DIM, width=1)
        draw.text((x - 20, y + 8), f"{t:.2f}s", fill=DIM, font=font)


def load_frames(video: Path, start: float, end: float, n: int) -> list[Image.Image]:
    with tempfile.TemporaryDirectory() as tmp:
        frames = [Image.open(p).convert("RGB") for p in extract_frames(video, start, end, n, Path(tmp))]
    return [f.resize((int(FRAME_H * (f.width / f.height)), FRAME_H), Image.LANCZOS) for f in frames]


def render_timeline(video: Path, start: float, end: float, out_path: Path, n_frames: int, transcript: Path | None) -> None:
    print(f"extracting {n_frames} frames from {start:.2f}s to {end:.2f}s")
    frames = load_frames(video, start, end, n_frames)
    canvas = Image.new("RGB", (canvas_width(frames), LABEL_Y + 60), BG)
    draw = ImageDraw.Draw(canvas, "RGBA")
    label_font = load_font(14)
    title = f"{video.name}   {start:.2f}s → {end:.2f}s   ({(end - start):.2f}s, {n_frames} frames)"
    draw.text((MARGIN, 12), title, fill=FG, font=load_font(22))
    axis = Axis(start, end, MARGIN, paste_filmstrip(canvas, frames, canvas.width - 2 * MARGIN))

    draw.rectangle((axis.x0, WAVE_Y, axis.x0 + axis.span, WAVE_Y + WAVE_H), fill=(28, 28, 34))
    entries = timed_in(json.loads(transcript.read_text())["words"], start, end) if transcript and transcript.exists() else []
    silences = find_silences(entries, start, end, SILENCE_S) if entries else []
    for a, b in silences:
        draw.rectangle((axis.x(a), WAVE_Y, axis.x(b), WAVE_Y + WAVE_H), fill=SILENCE)
    draw_waveform(draw, axis, compute_envelope(video, start, end, samples=max(axis.span, 200)))
    draw_words(draw, axis, [w for w in entries if w.get("type") == "word"], load_font(12))
    draw_ruler(draw, axis, label_font)
    if silences:
        legend = f"shaded bands = silences ≥ {SILENCE_S * 1000:.0f}ms ({len(silences)} gap(s))"
        draw.text((axis.x0, LABEL_Y + 30), legend, fill=DIM, font=label_font)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path, "PNG", optimize=True)
    print(f"saved: {out_path}  ({out_path.stat().st_size // 1024} KB)")


def canvas_width(frames: list[Image.Image]) -> int:
    return max(1920, sum(f.width for f in frames) + (len(frames) - 1) * GAP + 2 * MARGIN)


def main() -> None:
    ap = argparse.ArgumentParser(description="Filmstrip + waveform composite for a video range")
    ap.add_argument("video", type=Path)
    ap.add_argument("start", type=float, help="seconds")
    ap.add_argument("end", type=float, help="seconds")
    ap.add_argument("-o", "--output", type=Path, help="PNG path (default: edit/verify/<video>_<start>-<end>.png)")
    ap.add_argument("--n-frames", type=int, default=10)
    ap.add_argument("--transcript", type=Path, help="default: edit/transcripts/<video>.json")
    a = ap.parse_args()
    video = a.video.resolve()
    if not video.exists():
        sys.exit(f"video not found: {video}")
    if a.end <= a.start:
        sys.exit("end must be > start")
    edit = edit_dir(video.parent)
    out = a.output or edit / "verify" / f"{video.stem}_{a.start:.2f}-{a.end:.2f}.png"
    render_timeline(video, a.start, a.end, out, a.n_frames, a.transcript or edit / "transcripts" / f"{video.stem}.json")


if __name__ == "__main__":
    main()
