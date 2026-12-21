"""Colour grade: a named preset, a raw ffmpeg filter, or (default) a gentle correction worked out from the clip.

The automatic one aims for "clean without looking graded": it lifts dark clips, adds a little contrast to flat ones
and never shifts colour. For a look, name a preset such as warm_cinematic.

  python -m ratchet.grade <input> -o <output> [--preset NAME | --filter 'eq=contrast=1.1']
  python -m ratchet.grade <input>            print the filter it would use
  python -m ratchet.grade --list-presets
"""

from __future__ import annotations

import argparse
import re
import statistics
import subprocess
from pathlib import Path

from .media import probe_duration


PRESETS: dict[str, str] = {
    # Subtle baseline — barely perceptible cleanup. No color shift.
    # Use when auto-analysis isn't available or when you want a safe floor.
    "subtle": "eq=contrast=1.03:saturation=0.98",

    # Minimal corrective grade: light contrast + subtle S-curve, no color shifts.
    "neutral_punch": (
        "eq=contrast=1.06:brightness=0.0:saturation=1.0,"
        "curves=master='0/0 0.25/0.23 0.75/0.77 1/1'"
    ),

    # OPT-IN creative preset for retro/cinematic looks ONLY. Not a default.
    # +12% contrast, crushed blacks, -12% sat, warm shadows + cool highs, filmic curve.
    "warm_cinematic": (
        "eq=contrast=1.12:brightness=-0.02:saturation=0.88,"
        "colorbalance="
        "rs=0.02:gs=0.0:bs=-0.03:"
        "rm=0.04:gm=0.01:bm=-0.02:"
        "rh=0.08:gh=0.02:bh=-0.05,"
        "curves=master='0/0 0.25/0.22 0.75/0.78 1/1'"
    ),

    # Flat — no grade. Useful as a sentinel for "skip grading this source".
    "none": "",
}


def get_preset(name: str) -> str:
    """Return the ffmpeg filter string for a preset name. Empty string for 'none'."""
    if name not in PRESETS:
        raise KeyError(
            f"unknown preset '{name}'. Available: {', '.join(sorted(PRESETS))}"
        )
    return PRESETS[name]


# -------- Auto grade (data-driven, per-clip) --------------------------------


NEUTRAL = {"y_mean": 0.5, "y_std": 0.18, "sat_mean": 0.25}  # stats that call for no correction


def _signalstats(text: str) -> dict[str, list[float]]:
    """ffmpeg's `metadata=print` output -> {"YAVG": [one value per frame], ...}."""
    out: dict[str, list[float]] = {}
    for key, value in re.findall(r"lavfi\.signalstats\.(\w+)=(-?[\d.]+)", text):
        out.setdefault(key, []).append(float(value))
    return out


def _sample_frame_stats(video: Path, start: float, duration: float, n_samples: int = 10) -> dict[str, float]:
    """Mean brightness, spread and saturation (0..1) over about n_samples frames of a range."""
    fps = max(0.5, min(n_samples / max(duration, 0.1), 10.0))  # don't over-sample short clips
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-v", "error", "-ss", f"{start:.3f}", "-i", str(video),
           "-t", f"{duration:.3f}", "-vf", f"fps={fps:.2f},signalstats,metadata=print:file=-", "-f", "null", "-"]
    stats = _signalstats(subprocess.run(cmd, check=True, capture_output=True, text=True).stdout)
    if "YAVG" not in stats:
        return NEUTRAL
    top = 2 ** int(stats.get("YBITDEPTH", [8])[-1]) - 1  # values come in the source's own bit depth
    mean = {k: statistics.fmean(v) / top for k, v in stats.items()}
    # range / 4 is about one standard deviation
    return {"y_mean": mean["YAVG"], "y_std": (mean["YMAX"] - mean["YMIN"]) / 4, "sat_mean": mean["SATAVG"]}


def _ramp(x: float, x0: float, x1: float, y0: float, y1: float) -> float:
    """Straight line from (x0, y0) to (x1, y1), flat outside it."""
    return y0 + (y1 - y0) * max(0.0, min(1.0, (x - x0) / (x1 - x0)))


def correction(stats: dict[str, float]) -> str:
    """A gentle eq filter for these stats: clean, not graded. Never more than 10% on any axis, no colour shift."""
    spread, y, sat = stats["y_std"] * 4, stats["y_mean"], stats["sat_mean"]
    contrast = _ramp(spread, 0.50, 0.65, 1.08, 1.03) if spread < 0.65 else 1.03          # flat picture: a bit more
    gamma = _ramp(y, 0.30, 0.42, 1.10, 1.02) if y < 0.42 else 0.97 if y > 0.60 else 1.0   # dark: lift; bright: pull back
    saturation = 1.04 if sat < 0.18 else 0.96 if sat > 0.38 else 0.98                     # digital video runs a bit hot
    parts = {"contrast": contrast, "gamma": gamma, "saturation": saturation}
    return "eq=" + ":".join(f"{k}={v:.3f}" for k, v in parts.items() if abs(v - 1) > 0.005)


def auto_grade_for_clip(video: Path, start: float = 0.0, duration: float | None = None) -> tuple[str, dict[str, float]]:
    """(filter, stats): a subtle correction worked out from the clip itself."""
    stats = _sample_frame_stats(video, start, probe_duration(video) if duration is None else duration)
    return correction(stats), stats


def apply_grade(input_path: Path, output_path: Path, filter_string: str) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if not filter_string:
        cmd = [
            "ffmpeg", "-y", "-i", str(input_path),
            "-c", "copy", str(output_path),
        ]
    else:
        cmd = [
            "ffmpeg", "-y", "-i", str(input_path),
            "-vf", filter_string,
            "-c:v", "libx264", "-preset", "fast", "-crf", "18",
            "-pix_fmt", "yuv420p",
            "-c:a", "copy",
            "-movflags", "+faststart",
            str(output_path),
        ]
    subprocess.run(cmd, check=True)


def main() -> None:
    ap = argparse.ArgumentParser(description="Apply a color grade via ffmpeg filter chain")
    ap.add_argument("input", type=Path, nargs="?")
    ap.add_argument("-o", "--output", type=Path, help="without it: only print the filter")
    ap.add_argument("--preset", choices=PRESETS, help="default: a correction worked out from the clip")
    ap.add_argument("--filter", help="raw ffmpeg filter instead of a preset")
    ap.add_argument("--list-presets", action="store_true")
    a = ap.parse_args()
    if a.list_presets:
        print("\n".join(f"{name}: {f or '(no filter)'}" for name, f in PRESETS.items()))
        return
    if not a.input or not a.input.exists():
        ap.error(f"input not found: {a.input}")
    chosen = a.filter if a.filter is not None else get_preset(a.preset) if a.preset else auto_grade_for_clip(a.input)[0]
    print(f"filter: {chosen or '(none)'}")
    if a.output:
        apply_grade(a.input, a.output, chosen)
        print(f"done: {a.output}")


if __name__ == "__main__":
    main()
