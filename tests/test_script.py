"""The script file: read in any of the formats it has had, written in one, and never lost."""
from ratchet import script
from ratchet.script import Part


def test_paragraphs_carry_who_and_section_and_neither_is_spoken():
    text = "# T\n\n[me, Hook] First.\n\n[video] (a cat)\n\nNo brackets.\n"
    assert script.parse(text) == [Part("me", "Hook", "First."), Part("video", "", "(a cat)"), Part("me", "", "No brackets.")]
    assert script.spoken(text) == "First.\nNo brackets."
    assert script.plain(text) == "# T\n\nFirst.\n\n(a cat)\n\nNo brackets.\n"


def test_older_formats_keep_their_speakers_and_sections():
    assert script.parse('# T\nGUEST: "Hi."\nME: "Yo."\n') == [Part("video", "", "Hi."), Part("me", "", "Yo.")]
    old = '# T\n**Angle:** no\n## Hook (0-6s)\nPicture: me\nSay: "One."\n**The turn (6-9s)**\nSay: "Two."\n'
    assert script.parse(old) == [Part("me", "Hook", "One."), Part("me", "The turn", "Two.")]


def test_what_is_written_reads_back_the_same_whatever_it_looks_like():
    parts = [Part("me", "", "# not a heading"), Part("video", "CTA", "- [me] ME: say \"it\"")]
    assert script.parse(script.write(parts, "T")) == parts


def test_the_first_save_over_an_older_script_keeps_its_notes(tmp_path):
    old = '# T\n## Hook\nPicture: a cat\nSay: "One."\n'
    (tmp_path / "script.md").write_text(old)
    assert script.save(tmp_path, "T", [{"who": "me", "section": "Hook", "text": "One, two."}], script.version(tmp_path))
    [kept] = (tmp_path / "edit" / "script_history").iterdir()
    assert kept.read_text() == old and script.before(tmp_path)["parts"][0]["text"] == "One."
