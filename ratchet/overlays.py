"""Overlay builders shared by every video. A spec's `overlays(o)` calls these and returns the list:

    def overlays(o):
        return [o.sting(), o.screen("scr_stats", "../footage/screen.mov", [(0, 6)]),
                *o.reactions(THEM, "../footage/reaction.mov", PLACES, crop="crop=1020:1020:450:40"),
                o.motion("badge", "credit", {"value": "@them", "sub": "634K VIEWS"}, dur=3.3)]

Each builder renders a ProRes 4444 (alpha) clip into edit/animations/<ver>/ (brand-kit renders, which don't
depend on the cut, into animations/shared/, cached by their inputs) and returns its EDL overlay entry.
Timing comes from the beats file: o.beats[name] = [start, end] in output seconds.
A builder returns None when the dashboard's edits removed its line; the pipeline drops those.
Screens follow the version's layout: full layout = the recording fills the frame with the speaker cut out bottom-right;
window layout = a card in the graphics zone above the window (full=True: slides up over everything instead).
"""
from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path
from types import ModuleType

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from . import layout
from .cut import Clip
from .matte import cut_out
from . import theme as brand
from .spec import version
from .timeline import out_len

W, H, FPS = 1080, 1920, 30


def ff(*args) -> None:
    subprocess.run(["ffmpeg", "-v", "error", "-y", *map(str, args)], check=True)


def prores(inputs: list, graph: str, out: Path, dur: float, fade: float = 0.2) -> Path:
    """Run a filter graph ending in [v] -> alpha ProRes of exactly dur s, faded in/out."""
    f = f"fade=t=in:st=0:d={fade}:alpha=1,fade=t=out:st={dur - fade:.3f}:d={fade}:alpha=1"
    ff(*inputs, "-filter_complex", f"{graph};[v]format=yuva444p10le,{f},trim=duration={dur:.3f}[o]", "-map", "[o]",
       "-r", FPS, "-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-an", out)
    return out


def look(crop: tuple | None, dim: float) -> str:
    """Filter prefix for a recording: crop = (x, y, w) zooms on a 9:16 window w px wide; dim < 1 darkens it so a
    graphic on top reads."""
    f = f"crop={crop[2]}:{round(crop[2] * H / W)}:{crop[0]}:{crop[1]}," if crop else ""
    return f + (f"colorchannelmixer=rr={dim}:gg={dim}:bb={dim}," if dim else "")


def entry(out: Path, edit: Path, t0: float, dur: float, **kw) -> dict:
    return {"file": str(Path(out).relative_to(edit)), "x": 0, "y": 0, "start_in_output": round(t0, 3),
            "duration": round(dur, 3), **kw}


def motion_key(template: str, ver: str, dur: float, vars_: dict) -> str:
    return hashlib.sha1(json.dumps([template, ver, round(dur, 3), vars_], sort_keys=True).encode()).hexdigest()[:10]


def cached(out: Path, src: str, make) -> Path:
    """make(out) unless out was already rendered from this template text (sidecar <out>.sha), so an edited or
    theme-replaced template re-renders while its file name (and the EDL) stays the same."""
    # ponytail: the template text only; a brand.css / theme.toml change still needs the cached .mov deleted
    sig, sha = out.with_suffix(".sha"), hashlib.sha1(src.encode()).hexdigest()[:10]
    if not (out.exists() and sig.exists() and sig.read_text() == sha):
        make(out)
        sig.write_text(sha)
    return out


def overshoot(u: float, k: float = 1.7) -> float:
    u = min(max(u, 0), 1) - 1
    return 1 + (k + 1) * u ** 3 + k * u ** 2


class Overlays:
    def __init__(self, spec: ModuleType, ver: str, edl: dict, beats: dict, base):
        """base: the rendered base video, or a function rendering it (only full-layout screens need it)."""
        self.spec, self.ver, self.edl, self.beats, self._base = spec, ver, edl, beats, base
        self.edit, self.v = spec.EDIT, version(spec, ver)
        self.out = self.edit / "animations" / ver
        self.shared = self.edit / "animations" / "shared"
        self.out.mkdir(parents=True, exist_ok=True)
        self.shared.mkdir(parents=True, exist_ok=True)
        self.rate = getattr(spec, "RATE", "30/1")
        self.later = []  # renders needing the final base: run them after the layout mix renders it

    @property
    def base(self) -> Path:
        if callable(self._base):
            self._base = self._base()
        return self._base

    # -- helpers -------------------------------------------------------------------------------------
    def span(self, beat) -> tuple[float, float]:
        """beat name, or (first, last) beat names -> (start, duration) from the first's start to the last's end."""
        a, b = (beat, beat) if isinstance(beat, str) else beat
        t0, t1 = self.beat(a)[0], self.beat(b)[1]
        return t0, t1 - t0

    def off(self, beat) -> bool:
        """True when the page's edits took this beat (or either end of it) out of the cut, or put the ends out of order."""
        names = (beat,) if isinstance(beat, str) else beat
        if {n.removeprefix("item_") for n in names} & set(self.edl.get("gone", [])):
            return True
        return "gone" in self.edl and self.span(beat)[1] <= 0

    def beat(self, name: str) -> list[float]:
        """[start, end] of an anchor, or of a script line by its name (with or without "item_")."""
        found = self.beats.get(name) or self.beats.get(f"item_{name}")
        if not found:
            raise SystemExit(f"no line or anchor named {name!r}; have {', '.join(k.removeprefix('item_') for k in self.beats if k != 'total')}")
        return found

    def entry(self, out: Path, t0: float, dur: float, **kw) -> dict:
        return entry(out, self.edit, t0, dur, **kw)

    def path(self, p: str | Path) -> Path:
        return (self.edit / p).resolve()

    def recording(self, src: str, spans: list[tuple[float, float]], dur: float, crop=None, dim: float = 0) -> tuple[list, str]:
        """A screen recording's spans joined and time-fit (sped up, never cut) to dur -> inputs + graph making [bg]."""
        k = max(1.0, sum(b - a for a, b in spans) / dur)  # ponytail: shorter than the beat just holds its last frame
        parts = "".join(f"[0:v]trim={a}:{b},setpts=PTS-STARTPTS[p{i}];" for i, (a, b) in enumerate(spans))
        cat = "".join(f"[p{i}]" for i in range(len(spans))) + f"concat=n={len(spans)}:v=1:a=0,"
        return ["-i", self.path(src)], (parts + cat + f"setpts=PTS/{k:.4f},{look(crop, dim)}scale={W}:{H}:flags=lanczos,fps={FPS},"
                                        f"tpad=stop_mode=clone:stop_duration={dur:.2f},format=rgba[bg];")

    # -- builders ------------------------------------------------------------------------------------
    def sting(self, beat: str = "sting", logo: str = "sting_logo", logo_at: float = 2.9) -> dict | None:
        """The theme's sting (assets/sting.mp4) under a line, its logo (formed at logo_at s) landing on beat `logo`."""
        if self.off(beat) or self.off(logo):
            return None
        t0, dur = self.span(beat)
        start = max(0.0, logo_at - (self.beats[logo][0] - t0))
        g = (f"[0:v]trim=start={start:.3f}:duration={dur:.3f},setpts=PTS-STARTPTS,fps={FPS},"
             f"scale=-2:1100,crop=1080:1100,pad=1080:1920:0:150:color=0x{brand.get()['colors']['sting_bg'][1:]},format=rgba[v]")
        return self.entry(prores(["-i", brand.asset("sting.mp4")], g, self.out / "sting.mov", dur, fade=0.12), t0, dur)

    def header(self, beat, kicker: str, title: str) -> dict | None:
        """Section title at the top of the window layout's graphics zone."""
        return self.motion("header", beat, {"kicker": kicker, "title": title, "theme": self.v.theme}, zone="above")

    def cues(self, beat: str, words: list[str]) -> list[float]:
        """Seconds from the beat's start at which each cue word is spoken (in order)."""
        from .timeline import cue_times
        if self.off(beat):
            return [0.0] * len(words)
        rr = self.edl["ranges"]
        ts = {r["source"]: json.loads((self.edit / "transcripts" / f"{r['source']}.json").read_text())["words"]
              for r in rr if r["beat"] == beat and (self.edit / "transcripts" / f"{r['source']}.json").exists()}
        return [round(t - self.beats[f"item_{beat}"][0], 3) for t in cue_times(rr, ts, beat, words, self.rate)]

    def motion(self, template: str, beat, vars_: dict, dur: float | None = None, cues: list[str] | None = None,
               zone: str | None = None) -> dict | None:
        """Motion template (ratchet.motion) at a beat; rendered once per (template, vars, dur).
        cues: words said in that script line -> vars["cues"] = "s1,s2,..." (seconds from the start), so the
        template moves on the word. zone="above": a graphic over the window (keeps the speaker in the window, see layout.mix)."""
        from .motion import render, sources
        if self.off(beat):
            return None
        t0, span = self.span(beat)
        dur = dur or span
        if cues:
            name = beat if isinstance(beat, str) else beat[0]
            vars_ = {**vars_, "cues": ",".join(f"{t:.3f}" for t in self.cues(name.removeprefix("item_"), cues))}
        out = self.shared / f"{template}_{motion_key(template, 'mobile', dur, vars_)}.mov"
        src = next((f.read_text() for f in sources() if f.stem == template), "")
        cached(out, src, lambda o: render(template, "mobile", dur, vars_, o))
        return self.entry(out, t0, min(dur, self.beats["total"] - t0), **({"zone": zone} if zone else {}))

    def screen(self, name: str, src: str, spans: list[tuple[float, float]], full: bool = False, me: bool | None = None,
               crop: tuple | None = None, dim: float = 0, light: bool = False) -> dict | None:
        """light: a white app screen, so captions over it turn dark grey.
        me: the speaker's cutout bottom-right over a full-screen recording (default: full layout yes, window layout no);
        crop (x, y, w): zoom on part of it; dim: darken it under a graphic."""
        if self.off(name):
            return None
        t0, dur = self.span(name)
        inputs, g = self.recording(src, spans, dur, crop, dim)
        me = self.v.layout != "window" if me is None else me
        out = self.out / f"{name}.mov"
        if self.v.layout == "window" and not full:
            return self.entry(self._card(inputs, g, out, dur), t0, dur, zone="above")
        if not me:  # full-screen moment: slides up over the window
            return self.entry(prores(inputs, g + "[bg]null[v]", out, dur, fade=0.01), t0, dur, enter="up")
        # full layout: the speaker cut out of the rendered base (9:16, eyes on the third line), bottom-right, soft side edges
        g += ("[1:v]setpts=PTS-STARTPTS,format=rgba,"
              "geq=r='r(X,Y)':g='g(X,Y)':b='b(X,Y)':a='alpha(X,Y)*min(1,min(X,W-X)/70)'[me];"
              f"[bg][me]overlay={W - 470}:{H - 620}[v]")
        def render():  # noqa: E306
            me = cut_out(self.base, ss=t0, seconds=dur + 0.1, vf="crop=1080:1500:0:120,scale=-2:620:flags=lanczos", quiet=True)
            prores([*inputs, "-i", me], g, out, dur, fade=0.15)
        self.later.append(render)
        return self.entry(out, t0, dur, **({"light": True} if light else {}))

    def _card(self, inputs: list, g: str, out: Path, dur: float) -> Path:
        """Screen recording as a rounded card with an accent rim and glow in the window layout's graphics zone."""
        x0, y0, x1, y1 = layout.card_box()
        cw, ch, r = x1 - x0, y1 - y0, 34
        rim = layout.palette(self.v.theme)["outline"]
        mask, chrome = self.out / "_card_mask.png", self.out / f"_card_chrome_{self.v.theme}_{layout.key(self.v.theme)}.png"
        m = Image.new("L", (cw, ch), 0)
        ImageDraw.Draw(m).rounded_rectangle([0, 0, cw - 1, ch - 1], r, fill=255)
        m.save(mask)
        c = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        ImageDraw.Draw(c).rounded_rectangle([x0 - 6, y0 - 6, x1 + 5, y1 + 5], r + 6, fill=(*rim, 150))
        c = c.filter(ImageFilter.GaussianBlur(22))
        ImageDraw.Draw(c).rounded_rectangle([x0 - 6, y0 - 6, x1 + 5, y1 + 5], r + 6, outline=(*rim, 255), width=6)
        c.save(chrome)
        g += (f"[bg]scale={cw}:{ch}:flags=lanczos[s];[s][1:v]alphamerge[sm];"
              f"[2:v]format=rgba[c];[c][sm]overlay={x0}:{y0}[v]")
        return prores([*inputs, "-loop", "1", "-i", mask, "-loop", "1", "-i", chrome], g, out, dur, fade=0.2)

    def pointer(self, name: str, src: str, at: float, point: tuple[int, int]) -> dict | None:
        """Still of a recording at `at` s, yellow ring + arrow on `point` (1080x1920 px), full frame."""
        if self.off(name):
            return None
        t0, dur = self.span(name)
        png = self.out / f"{name}.png"
        ff("-ss", at, "-i", self.path(src), "-frames:v", "1", "-vf", f"scale={W}:{H}", png)
        im = Image.open(png).convert("RGBA")
        d = ImageDraw.Draw(im)
        x, y = point
        d.ellipse([x - 85, y - 85, x + 85, y + 85], outline=(*brand.rgb('pointer'), 255), width=12)
        tip, tail = (x + 80, y - 80), (x + 330, y - 330)  # arrow from the upper right into the ring
        d.line([tail, tip], fill=(*brand.rgb('pointer'), 255), width=22)
        d.polygon([tip, (tip[0] + 75, tip[1] - 15), (tip[0] + 15, tip[1] - 75)], fill=(*brand.rgb('pointer'), 255))
        im.save(png)
        return self.entry(prores(["-loop", "1", "-i", png], f"[0:v]fps={FPS},format=rgba[v]", self.out / f"{name}.mov", dur,
                                 fade=0.15), t0, dur)

    def reactions(self, clip: Clip, take: str, places: list[tuple], crop: str, size: int = 640) -> list[dict]:
        """Me (cut out of a reaction take, synced to the clip by audio) small in a bottom corner over every line of
        `clip`. places[i] = (side, px size, tilt deg, lift px) per line; a line spliced from several ranges keeps one
        place, pops in on its first part and fades out on its last."""
        from .sync import offset
        take_p, clip_p = self.path(take), self.path(clip.file)
        rr, ov, off, i, part = self.edl["ranges"], [], 0.0, -1, 0
        for k, r in enumerate(rr):
            dur = out_len(r, self.rate)
            if r["source"] == clip.name:
                same = k and rr[k - 1]["source"] == r["source"] and rr[k - 1]["beat"] == r["beat"]
                i, part = (i, part + 1) if same else (i + 1, 0)
                last = not (k + 1 < len(rr) and rr[k + 1]["source"] == r["source"] and rr[k + 1]["beat"] == r["beat"])
                rs = offset(clip_p, r["start"], r["end"], take_p)
                piece = cut_out(take_p, ss=rs, seconds=dur + 0.1, vf=f"{crop},scale={size}:{size}:flags=lanczos", quiet=True)
                ov.append(self._small(piece, places[i % len(places)], self.out / f"me_{i}_{part}.mov", off, dur, size, part, last))
            off += dur
        return ov

    def _small(self, piece: Path, place: tuple, out: Path, t0: float, dur: float, size: int, part: int, last: bool) -> dict:
        side, px, tilt, lift = place
        cx = 235 if side == "left" else W - 235
        dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(piece), "-t", f"{dur:.3f}", "-vf", f"fps={FPS}",
                                "-pix_fmt", "rgba", "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
        fade = ",".join(([] if part else ["fade=t=in:st=0:d=0.15:alpha=1"]) +
                        ([f"fade=t=out:st={dur - 0.15:.3f}:d=0.15:alpha=1"] if last else [])) or "null"
        enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgba", "-s", f"{W}x{H}",
                                "-r", str(FPS), "-i", "-", "-vf", f"format=yuva444p10le,{fade}", "-c:v", "prores_ks",
                                "-profile:v", "4444", "-pix_fmt", "yuva444p10le", "-an", str(out)], stdin=subprocess.PIPE)
        fade_h = int(size * 0.22)  # soft bottom edge
        mask = Image.new("L", (size, size), 255)
        mask.paste(Image.linear_gradient("L").rotate(180).resize((size, fade_h)), (0, size - fade_h))
        blank = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        for f in range(round(dur * FPS)):
            raw = dec.stdout.read(size * size * 4)
            if len(raw) < size * size * 4:
                break
            s = max(2, round(px * (0.95 + 0.05 * overshoot(f / FPS / 0.25)))) if not part else px
            me = Image.frombytes("RGBA", (size, size), raw)
            me.putalpha(ImageChops.multiply(me.getchannel("A"), mask))
            me = me.resize((s, s), Image.LANCZOS).rotate(tilt, resample=Image.BICUBIC, expand=True)
            frame = blank.copy()
            frame.paste(me, (round(cx - me.width / 2), round(H - me.height + 0.08 * s - lift)), me)
            enc.stdin.write(frame.tobytes())
        enc.stdin.close()
        enc.wait()
        dec.wait()
        return self.entry(out, t0, dur)
