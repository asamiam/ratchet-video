"""The look: core defaults (kit/theme.toml) overlaid key by key by the workspace theme folder:
  theme.toml   colours, fonts, window-layout backgrounds (any subset of kit/theme.toml)
  assets/      sting.mp4 (o.sting), logo.png (end_card), anything a template or spec references
  motion/      extra templates, or same-named ones replacing the core's
  brand.css    extra CSS appended after the core rules (colours already come from theme.toml)
  THEME.md     voice for scripts and posts (read by Claude, not by code)
"""
from __future__ import annotations

import tomllib
from functools import cache
from pathlib import Path

from .paths import KIT, THEME


def merge(a: dict, b: dict) -> dict:
    return {k: merge(a[k], v) if isinstance(v, dict) and isinstance(a.get(k), dict) else v for k, v in {**a, **b}.items()}


@cache
def get() -> dict:
    t = tomllib.loads((KIT / "theme.toml").read_text())
    if THEME and (THEME / "theme.toml").exists():
        t = merge(t, tomllib.loads((THEME / "theme.toml").read_text()))
    return t


def hex_rgb(h: str) -> tuple[int, int, int]:
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def rgb(key: str) -> tuple[int, int, int]:
    return hex_rgb(get()["colors"][key])


def asset(name: str) -> Path:
    for d in (THEME / "assets" if THEME else None, KIT / "assets"):
        if d and (d / name).exists():
            return d / name
    raise SystemExit(f"no {name} in the theme: put it in {THEME or '<your theme>'}/assets/")


def css() -> str:
    """Theme colours + font as CSS variables (--bg, --accent, --accent-light, ..., --font) for the templates."""
    t = get()
    props = {f"--{k.replace('_', '-')}": v for k, v in t["colors"].items()} | {"--font": t["css_font"]}
    return "\n:root { " + "; ".join(f"{k}:{v}" for k, v in props.items()) + " }\n"
