"""A workspace theme overrides the core look: colours/fonts (theme.toml), assets, motion templates, brand.css."""
import pytest

from ratchet import motion, theme


@pytest.fixture
def custom(tmp_path, monkeypatch):
    t = tmp_path / "theme"
    (t / "assets").mkdir(parents=True)
    (t / "motion").mkdir()
    (t / "theme.toml").write_text('font = "Futura Bold"\n[colors]\naccent = "#c81e5a"\n'
                                  '[window.dark]\noutline = [240, 90, 40]\n')
    (t / "assets" / "sting.mp4").write_bytes(b"x")
    (t / "motion" / "promo.html").write_text("<html data-composition-variables='[]'></html>")
    (t / "brand.css").write_text(".extra{}")
    monkeypatch.setattr(theme, "THEME", t)
    monkeypatch.setattr(motion, "THEME", t)
    theme.get.cache_clear()
    yield t
    theme.get.cache_clear()


def test_theme_overrides_keys_and_keeps_core_defaults(custom):
    t = theme.get()
    assert t["font"] == "Futura Bold"
    assert theme.rgb("accent") == (200, 30, 90)
    assert "highlight" in t["colors"]                      # untouched default survives
    assert t["window"]["dark"]["outline"] == [240, 90, 40]
    assert "grid" in t["window"]["dark"]                   # sibling keys merged, not replaced


def test_asset_comes_from_theme_and_missing_one_says_where(custom):
    assert theme.asset("sting.mp4") == custom / "assets" / "sting.mp4"
    with pytest.raises(SystemExit, match="logo.png"):
        theme.asset("logo.png")


def test_css_exposes_colours_and_font_as_variables(custom):
    css = theme.css()
    assert "--accent:#c81e5a" in css and "--accent-light:" in css and "--font:" in css


def test_stage_merges_core_and_theme_templates_and_css(custom, tmp_path):
    d = motion.stage(tmp_path / "cache")
    try:
        assert (d / "kinetic.html").exists() and (d / "promo.html").exists()
        css = (d / "brand.css").read_text()
        assert css.index(".glass") < css.index("--accent:#c81e5a") < css.index(".extra{}")
        assert (d / "assets" / "sting.mp4").exists()
        assert "promo" in motion.templates()
    finally:
        motion.unstage(d)
    assert not d.exists() and (custom / "assets" / "sting.mp4").exists()
