"""Render a video from an EDL.

The order matters:

  1. Per-segment extract with color grade + 30ms audio fades baked in
  2. Lossless -c copy concat into base.mp4
  3. If overlays or subtitles: single filter graph that overlays animations
     (with PTS shift so frame 0 lands at the overlay window start)
     and applies `subtitles` filter LAST → final.mp4

Optionally builds a master SRT from the per-source transcripts + EDL
output-timeline offsets, styled with SUB_FORCE_STYLE.

Usage:
    python -m ratchet.render <edl.json> -o final.mp4
    python -m ratchet.render <edl.json> -o preview.mp4 --preview
    python -m ratchet.render <edl.json> -o final.mp4 --build-subtitles
    python -m ratchet.render <edl.json> -o final.mp4 --no-subtitles
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

from .captions import build_master_srt
from .grade import auto_grade_for_clip, get_preset
from .media import TONEMAP_CHAIN, fit, is_hdr_source, parse_fps, probe_source_fps, resolve_path, resolve_subtitles_path, run
from .timeline import edl_rate, frames_out
from .zoom import reframe_plan, zoom_vf


# -------- Subtitle style (bold-overlay, proven at 1920×1080 and 1080×1920) --
#
# MarginV is NOT taste — it is a platform safe-zone rule.
# TikTok / IG Reels / Shorts UI (caption, username, music, right-rail actions)
# covers roughly the bottom ~25–30% of a 1080×1920 frame. Captions placed near
# the bottom edge get clipped or obscured by the UI. libass auto-scales the
# render canvas relative to PlayResY=288, so MarginV=90 lands the caption
# baseline roughly 30% up from the bottom on any aspect — clear of the UI on
# every major vertical-video platform. Do not drop this below ~75 without a
# specific reason.
SUB_FORCE_STYLE = (
    "FontName=Helvetica,FontSize=18,Bold=1,"
    "PrimaryColour=&H00FFFFFF,OutlineColour=&H00000000,BackColour=&H00000000,"
    "BorderStyle=1,Outline=2,Shadow=0,"
    "Alignment=2,MarginV=90"
)


AUTO = "__AUTO__"  # grade: "auto" -> each range is analyzed on its own


def resolve_grade_filter(grade_field: str | None) -> str:
    """The EDL's 'grade' field can be a preset name, a raw ffmpeg filter, or 'auto'.

    Returns the filter string to embed into the per-segment -vf chain.
    For 'auto', returns AUTO, resolved per segment.
    """
    if not grade_field:
        return ""
    if grade_field == "auto":
        return AUTO
    # Preset names are short identifiers, filter strings contain '=' or ','.
    if re.fullmatch(r"[a-zA-Z0-9_\-]+", grade_field):
        try:
            return get_preset(grade_field)
        except KeyError:
            print(f"warning: unknown preset '{grade_field}', using as raw filter")
            return grade_field
    return grade_field


def chain_dims(source: Path, seg_start: float, vf: str) -> tuple[int, int]:
    """Exact frame size the filter chain so far produces (ffmpeg's own -2 rounding, no guessing)."""
    err = subprocess.run(["ffmpeg", "-hide_banner", "-v", "info", "-ss", f"{seg_start:.3f}", "-i", str(source),
                          "-frames:v", "1", "-vf", f"{vf},showinfo", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    m = re.search(r"showinfo.* s:(\d+)x(\d+)", err)
    if not m:
        raise RuntimeError(f"could not probe frame size for {source}")
    return int(m.group(1)), int(m.group(2))


QUALITY = {  # x264 (preset, crf): final, QC preview, cut-point draft (720p)
    "final": ("fast", "20"), "preview": ("medium", "22"), "draft": ("ultrafast", "28"),
}


def video_filters(source: Path, draft: bool, grade_filter: str, speed: float, vf_extra: str) -> list[str]:
    """Tone-map, scale (portrait by height), grade, speed, layout: everything before zoom and frame rate."""
    parts = [TONEMAP_CHAIN] if is_hdr_source(source) else []
    parts.append(fit(source, 1280 if draft else 1920))
    parts += [grade_filter] if grade_filter else []
    parts += [f"setpts=PTS/{speed}"] if speed != 1.0 else []
    return parts + ([vf_extra] if vf_extra else [])  # layout (crop/stack for vertical) runs after scale


def audio_filters(speed: float, gain_db: float, out_dur: float) -> str:
    """Speed, level, exactly out_dur seconds, and 30ms fades at both edges (Rule 3) so cuts don't pop."""
    tempo, left = [], speed
    while left > 2.0:  # atempo caps at 2.0 per instance
        tempo.append("atempo=2.0")
        left /= 2.0
    tempo += [f"atempo={left:.4f}"] if speed != 1.0 else []
    level = [f"volume={gain_db}dB"] if gain_db else []
    return ",".join([*tempo, *level, "aresample=48000", "apad", f"atrim=end_sample={round(out_dur * 48000)}",
                     f"afade=t=in:st=0:d=0.03,afade=t=out:st={max(0.0, out_dur - 0.03):.3f}:d=0.03"])


def extract_segment(source: Path, seg_start: float, duration: float, grade_filter: str, out_path: Path, *,
                    preview: bool = False, draft: bool = False, rate: str | None = None, speed: float = 1.0,
                    vf_extra: str = "", zoom: dict | None = None, gain_db: float = 0.0) -> None:
    """Extract a cut range as its own MP4 with grade + 30ms audio fades baked in.

    `rate` is the one the caller resolved for the whole render: every segment must share it, or the lossless concat
    (Rule 2) breaks. Standalone, the source's own rate is kept (24 if it can't be probed).
    """
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_rate = rate if rate is not None else (probe_source_fps(source) or "24")
    # A/V lock: exactly n video frames and exactly n/fps seconds of audio per segment. Without this,
    # setpts/atempo segments come out 1-2 frames long on video only, and the concat drifts audio vs
    # video (and captions) ~1s over 15 minutes.
    n_frames = frames_out(duration, speed, out_rate)
    out_dur = float(n_frames / Fraction(out_rate))
    vf = video_filters(source, draft, grade_filter, speed, vf_extra)
    if zoom:
        w, h = chain_dims(source, seg_start, ",".join(vf))
        vf.append(zoom_vf(zoom, w, h, out_dur, seg_start, speed))
    vf += [f"fps={out_rate}", "tpad=stop_mode=clone:stop_duration=1"]  # never short of n frames
    preset, crf = QUALITY["draft" if draft else "preview" if preview else "final"]
    cmd = [
        "ffmpeg", "-y",
        "-ss", f"{seg_start:.3f}",
        "-t", f"{duration:.3f}",  # input-side: source seconds, so speed ramps work
        "-i", str(source),
        "-vf", ",".join(vf),
        "-af", audio_filters(speed, gain_db, out_dur),
        "-c:v", "libx264", "-preset", preset, "-crf", crf,
        "-pix_fmt", "yuv420p", "-r", out_rate, "-frames:v", str(n_frames),
        # PCM, not AAC: every AAC segment starts with a 1024-sample priming packet (pts -21ms) that
        # concat -c copy plays instead of skipping -> audio lands ~25ms later at EVERY join (4s over 134).
        "-c:a", "pcm_s16le", "-ar", "48000",
        str(out_path),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


class Framing:
    """Which zoom each range gets: reframing onto the eyes, plus any effect zoom the EDL asks for."""

    def __init__(self, edl: dict, edit_dir: Path):
        self.edl, self.edit_dir, self._tracks = edl, edit_dir, {}
        self.plan = reframe_plan(edl, self.eyes) if edl.get("reframe", True) else [None] * len(edl["ranges"])

    def eyes(self, src: str) -> list[dict]:
        if src not in self._tracks:
            from .eyes import track  # lazy: needs cv2
            try:
                self._tracks[src] = track(resolve_path(self.edl["sources"][src], self.edit_dir), self.edit_dir / "faces")
            except (subprocess.CalledProcessError, OSError, KeyError, IndexError) as e:  # no face data never fails a render
                print(f"  eyes: can't track {src} ({type(e).__name__}) -> no reframe")
                self._tracks[src] = []
        return self._tracks[src]

    def zoom(self, i: int, vf: str) -> dict | None:
        """The zoom for range i, anchored on the eyes unless it says where to look."""
        r = self.edl["ranges"][i]
        zoom = r.get("zoom")
        if self.plan[i]:  # reframe: eyes centred on the thirds line (+ any effect zoom on top)
            base, eye = self.plan[i]
            print(f"        reframe {base:.3f}x (eyes {eye[0]:.2f}, {eye[1]:.2f} -> centre, upper third)")
            return {**(zoom or {"type": "hold"}), "base": base, "eyes": eye}
        if not zoom or "focus" in zoom or "eyes" in zoom or vf:
            return zoom
        from .eyes import eyes_in
        pt = eyes_in(self.eyes(r["source"]), float(r["start"]), float(r["end"]))
        print(f"        zoom anchor: {f'eyes at {pt[0]:.2f}, {pt[1]:.2f}' if pt else 'no face -> centre'}")
        return {**zoom, "eyes": [round(pt[0], 4), round(pt[1], 4)]} if pt else zoom


def extract_all_segments(edl: dict, edit_dir: Path, preview: bool, draft: bool = False, fps: str | None = None) -> list[Path]:
    """Extract every EDL range into edit_dir/clips_graded/seg_NNN_<source>.mov -> their paths, in order.

    One frame rate for the whole render (--fps, else the first source's): the lossless concat needs it.
    `grade: "auto"` analyzes each range and corrects it on its own; anything else applies to all of them.
    """
    grade = resolve_grade_filter(edl.get("grade"))
    clips_dir = edit_dir / ("clips_draft" if draft else "clips_preview" if preview else "clips_graded")
    clips_dir.mkdir(parents=True, exist_ok=True)
    out_rate = edl_rate(edl, edit_dir, fps)
    framing = Framing(edl, edit_dir)
    print(f"extracting {len(edl['ranges'])} segment(s) → {clips_dir.name}/  @ {out_rate} fps"
          f"{' (forced)' if fps is not None else ' (from source)'}")
    paths = []
    for i, r in enumerate(edl["ranges"]):
        src = resolve_path(edl["sources"][r["source"]], edit_dir)
        start, end = float(r["start"]), float(r["end"])
        out = clips_dir / f"seg_{i:03d}_{r['source']}.mov"  # .mov: holds PCM audio
        print(f"  [{i:02d}] {r['source']}  {start:7.2f}-{end:7.2f}  ({end - start:5.2f}s)  {r.get('beat') or r.get('note') or ''}")
        look = grade
        if grade == AUTO:
            look, _ = auto_grade_for_clip(src, start=start, duration=end - start)
            print(f"        grade: {look or '(none)'}")
        vf = r.get("vf", edl.get("vf", ""))
        zoom = framing.zoom(i, vf)
        extract_segment(src, start, end - start, look, out, preview=preview, draft=draft, rate=out_rate,
                        speed=float(r.get("speed", 1.0)), vf_extra=vf, zoom=zoom,
                        gain_db=float(r.get("gain_db", 0.0)))  # per-range level match (e.g. a clip from elsewhere)
        if r.get("layout", edl.get("layout", "full")) == "window":
            from . import layout
            theme = edl.get("theme", "dark")
            layout.apply(out, edit_dir, key=json.dumps([src.name, start, end, r.get("vf", ""), zoom, r.get("speed")]),
                         theme=theme, rate=out_rate)
            print(f"        window layout ({theme})")
        paths.append(out)
    return paths


# -------- Lossless concat ----------------------------------------------------


def quoted(path: Path | str) -> str:
    """A path inside ffmpeg's single quotes, whatever is in it."""
    return "'" + str(path).replace("'", r"'\''") + "'"


def concat_segments(segment_paths: list[Path], out_path: Path, edit_dir: Path) -> None:
    """Video: lossless concat (-c:v copy). Audio: PCM segments -> AAC encoded once, here."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    concat_list = edit_dir / "_concat.txt"
    concat_list.write_text("".join(f"file {quoted(p.resolve())}\n" for p in segment_paths))

    cmd = [
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0",
        "-i", str(concat_list),
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart",
        str(out_path),
    ]
    print(f"concat → {out_path.name}")
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    concat_list.unlink(missing_ok=True)


# -------- Loudness normalization (social-ready audio) -----------------------


# Social-media standard: -14 LUFS integrated, -1 dBTP peak, LRA 11 LU.
# Matches YouTube / Instagram / TikTok / X / LinkedIn normalization targets.
LOUDNORM_I = -14.0
LOUDNORM_TP = -1.0
LOUDNORM_LRA = 11.0


def measure_loudness(video_path: Path) -> dict[str, str] | None:
    """Run ffmpeg loudnorm first pass and parse the JSON measurement.

    Returns a dict with measured_i, measured_tp, measured_lra, measured_thresh,
    target_offset, or None if measurement failed.
    """
    filter_str = (
        f"loudnorm=I={LOUDNORM_I}:TP={LOUDNORM_TP}:LRA={LOUDNORM_LRA}:print_format=json"
    )
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-nostats",
        "-i", str(video_path),
        "-af", filter_str,
        "-vn", "-f", "null", "-",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    # loudnorm prints the JSON to stderr at the end of the run
    stderr = proc.stderr

    # Find the JSON block — loudnorm output contains a `{ ... }` block
    start = stderr.rfind("{")
    end = stderr.rfind("}")
    if start == -1 or end == -1 or end <= start:
        return None
    try:
        data = json.loads(stderr[start : end + 1])
    except json.JSONDecodeError:
        return None
    needed = {"input_i", "input_tp", "input_lra", "input_thresh", "target_offset"}
    if not needed.issubset(data.keys()):
        return None
    return data


def apply_loudnorm_two_pass(input_path: Path, output_path: Path, preview: bool = False) -> None:
    """Write a loudness-normalized copy. Two passes (measure, then correct); one, a little less exact, for a
    preview or when measuring fails."""
    target = f"loudnorm=I={LOUDNORM_I}:TP={LOUDNORM_TP}:LRA={LOUDNORM_LRA}"
    m = None if preview else measure_loudness(input_path)
    if m:
        print(f"  loudness: measured I={m['input_i']} LUFS  TP={m['input_tp']}  LRA={m['input_lra']}")
        target += (f":measured_I={m['input_i']}:measured_TP={m['input_tp']}:measured_LRA={m['input_lra']}"
                   f":measured_thresh={m['input_thresh']}:offset={m['target_offset']}:linear=true")
    else:
        print(f"  loudness: 1 pass{'' if preview else ' (could not measure)'}")
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-nostats",
        "-i", str(input_path),
        "-c:v", "copy",
        "-af", target,
        "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
        "-movflags", "+faststart",
        str(output_path),
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


# -------- Final compositing (Rule 1 + Rule 4) -------------------------------


def overlay_y(ov: dict, h: int = 1920, d: float = 0.35) -> str:
    """Overlay y; "enter": "up" slides it in from below the frame over d s (ease-out cubic), e.g. a
    full-screen graphic taking over the window layout."""
    y = ov.get("y", 0)
    if ov.get("enter") != "up":
        return str(y)
    t = float(ov["start_in_output"])
    return f"'{y}+{h}*pow(1-clip((t-{t:.3f})/{d},0,1),3)':eval=frame"


def composite_filters(overlays: list[dict], subtitles: Path | None) -> str:
    """Overlays shifted so their first frame lands at start_in_output (Rule 4), stacked in order, subtitles LAST (Rule 1)."""
    starts = [float(ov["start_in_output"]) for ov in overlays]
    parts = [f"[{i}:v]setpts=PTS-STARTPTS+{t}/TB[a{i}]" for i, t in enumerate(starts, 1)]
    last = "[0:v]"
    for i, (ov, t) in enumerate(zip(overlays, starts, strict=True), 1):
        parts.append(f"{last}[a{i}]overlay=x={ov.get('x', 0)}:y={overlay_y(ov)}"
                     f":enable='between(t,{t:.3f},{t + float(ov['duration']):.3f})'[v{i}]")
        last = f"[v{i}]"
    if not subtitles:
        return ";".join([*parts, f"{last}null[outv]"])
    path = quoted(re.sub(r"([\\:'])", r"\\\1", str(subtitles.resolve())))      # escaped for the filter, then quoted for the graph
    # .ass files carry their own styles (e.g. per-word highlight): don't override them
    style = "" if subtitles.suffix == ".ass" else f":force_style='{SUB_FORCE_STYLE}'"
    return ";".join([*parts, f"{last}subtitles={path}{style}[outv]"])


def build_final_composite(base_path: Path, overlays: list[dict], subtitles_path: Path | None, out_path: Path,
                          edit_dir: Path) -> None:
    """Final pass: base → overlays → subtitles → out. With neither, a plain copy."""
    subs = subtitles_path if subtitles_path is not None and subtitles_path.exists() else None
    if not overlays and not subs:
        run(["ffmpeg", "-y", "-i", str(base_path), "-c", "copy", str(out_path)], quiet=True)
        return
    inputs = [arg for ov in overlays for arg in ("-i", str(resolve_path(ov["file"], edit_dir)))]
    cmd = [
        "ffmpeg", "-y",
        "-i", str(base_path), *inputs,
        "-filter_complex", composite_filters(overlays, subs),
        "-map", "[outv]",
        "-map", "0:a",
        "-c:v", "libx264", "-preset", "fast", "-crf", "18",
        "-pix_fmt", "yuv420p",
        "-c:a", "copy",
        "-movflags", "+faststart",
        str(out_path),
    ]
    print(f"compositing → {out_path.name}  ({len(overlays)} overlays, subtitles: {'yes' if subs else 'no'})")
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


# -------- Main ---------------------------------------------------------------


def main() -> None:
    ap = argparse.ArgumentParser(description="Render a video from an EDL")
    ap.add_argument("edl", type=Path, help="Path to edl.json")
    ap.add_argument("-o", "--output", type=Path, required=True, help="Output video path")
    ap.add_argument(
        "--preview",
        action="store_true",
        help="Preview mode: 1080p, medium, CRF 22 — evaluable for QC, faster than final.",
    )
    ap.add_argument(
        "--draft",
        action="store_true",
        help="Draft mode: 720p, ultrafast, CRF 28 — cut-point verification only.",
    )
    ap.add_argument(
        "--build-subtitles",
        action="store_true",
        help="Build master.srt from transcripts + EDL offsets before compositing",
    )
    ap.add_argument(
        "--no-subtitles",
        action="store_true",
        help="Skip subtitles even if the EDL references one",
    )
    ap.add_argument(
        "--no-loudnorm",
        action="store_true",
        help="Skip audio loudness normalization. Default is on (-14 LUFS, -1 dBTP, LRA 11).",
    )
    ap.add_argument(
        "--fps",
        type=parse_fps,
        default=None,
        help="Output frame rate. Default: preserve the source's frame rate "
             "(falls back to 24 if it can't be probed). Pass e.g. --fps 30 or "
             "--fps 30000/1001 to force.",
    )
    args = ap.parse_args()

    edl_path = args.edl.resolve()
    if not edl_path.exists():
        sys.exit(f"edl not found: {edl_path}")
    edl = json.loads(edl_path.read_text())
    edit_dir = edl_path.parent
    out_path = args.output.resolve()
    base_path = edit_dir / ("base_draft.mp4" if args.draft else "base_preview.mp4" if args.preview else "base.mp4")
    render_base(edl, edit_dir, base_path, preview=args.preview, draft=args.draft, fps=args.fps)

    subs_path: Path | None = None
    if not args.no_subtitles:
        if args.build_subtitles:
            subs_path = edit_dir / "master.srt"
            build_master_srt(edl, edit_dir, subs_path, fps=args.fps)
        elif edl.get("subtitles"):
            subs_path = resolve_subtitles_path(edl["subtitles"], edit_dir)
    finish(base_path, edl, edit_dir, out_path, subs_path, loudnorm=not args.no_loudnorm, draft=args.draft)


def render_base(edl: dict, edit_dir: Path, base_path: Path, preview: bool = False, draft: bool = False,
                fps: str | None = None) -> Path:
    """Steps 1-2: per-segment extract (grade, fades, framing, layout) -> lossless concat."""
    concat_segments(extract_all_segments(edl, edit_dir, preview=preview, draft=draft, fps=fps), base_path, edit_dir)
    return base_path


def finish(base_path: Path, edl: dict, edit_dir: Path, out_path: Path, subs_path: Path | None,
           loudnorm: bool = True, draft: bool = False) -> Path:
    """Steps 3-4: overlays (PTS-shifted) + subtitles LAST, then two-pass loudnorm."""
    overlays = edl.get("overlays") or []
    if not loudnorm:
        build_final_composite(base_path, overlays, subs_path, out_path, edit_dir)
    else:
        tmp_composite = out_path.with_suffix(".prenorm.mp4")
        build_final_composite(base_path, overlays, subs_path, tmp_composite, edit_dir)
        print("loudness normalization → social-ready (-14 LUFS / -1 dBTP / LRA 11)")
        apply_loudnorm_two_pass(tmp_composite, out_path, preview=draft)
        tmp_composite.unlink(missing_ok=True)
    print(f"\ndone: {out_path} ({out_path.stat().st_size / (1024 * 1024):.1f} MB)")
    return out_path


if __name__ == "__main__":
    main()
