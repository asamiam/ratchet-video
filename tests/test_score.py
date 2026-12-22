import json

import pytest

from ratchet import score

LINES = ["Big companies say the only way to use AI is to give them your data."]
LINES += ["You get AI and they learn everything about you."]
LINES += ["My AI found the hour that decides if I work out."]
LINES += [" ".join(["filler"] * 20)]
LINES += ["I figured it would say mornings.", "It is two in the afternoon.", "That is what we are doing here.", "The end."]
SCRIPT = "\n".join(LINES)


def mark(quote, to=None, strength=3):
    return {"quote": quote, "to": to, "strength": strength, "why": ""}


FULL = {
    "facts": [mark("use AI"), mark("the hour that decides"), mark("two in the afternoon")],
    "hooks": [mark("the only way", "they learn everything"), mark("I figured it would say mornings", "It is two")],
    "stakes": [mark("give them your data")],
    "arcs": [mark("You get AI", "they learn everything"), mark("I figured", "It is two in the afternoon")],
    "loops": [mark("My AI found the hour", "two in the afternoon")],
    "signature": [mark("what we are doing here"), mark("The end")],
}


def test_a_script_with_every_rung_is_a_maestro():
    r = score.score(SCRIPT, FULL)
    assert (r.total, r.level, r.name) == (100, 5, "Maestro")
    assert r.problems == []


def test_a_level_needs_every_rung_below_it():
    r = score.score(SCRIPT, {**FULL, "stakes": []})
    assert (r.total, r.level, r.name) == (80, 2, "Magician")


def test_weak_marks_earn_a_third_and_do_not_reach_the_level():
    weak = {k: [{**m, "strength": 1} for m in v] for k, v in FULL.items()}
    r = score.score(SCRIPT, weak)
    assert (r.total, r.level, r.name) == (35, 0, "Not a story yet")  # 2 of the 35 = no dead stretch, which has no strength


def test_a_quote_that_is_not_in_the_script_earns_nothing_and_is_named():
    r = score.score(SCRIPT, {**FULL, "stakes": [mark("your kids are at risk")]})
    assert r.level == 2
    assert r.problems == ['stakes: not in the script: "your kids are at risk"']


def test_a_loop_must_close_after_it_opens_and_not_right_away():
    never = score.score(SCRIPT, {**FULL, "loops": [mark("My AI found the hour")]})
    assert never.problems == ['loops: never paid off: "My AI found the hour"']
    assert (never.total, never.level) == (91, 3)
    at_once = score.score(SCRIPT, {**FULL, "loops": [mark("the only way", "they learn everything")]})
    assert (at_once.total, at_once.level) == (91, 3)


def test_a_late_stake_still_reaches_the_level_an_early_one_is_a_bonus():
    late = score.score(SCRIPT, {**FULL, "stakes": [mark("I figured it would say mornings")]})
    assert (late.total, late.level) == (98, 5)


def test_a_stretch_where_nothing_happens_is_reported():
    long = SCRIPT.replace("filler", "filler filler filler")
    r = score.score(long, FULL)
    assert len(r.dead) == 1
    assert r.total == 98


def test_solid_everywhere_is_an_architect_a_maestro_needs_an_unmistakable_signature():
    solid = {k: [{**m, "strength": 2} for m in v] for k, v in FULL.items()}
    r = score.score(SCRIPT, solid)
    assert (r.total, r.level) == (67, 4)
    unmistakable = [mark("what we are doing here"), mark("The end", strength=2)]
    assert score.score(SCRIPT, {**solid, "signature": unmistakable}).level == 5


def test_next_steps_start_with_the_rung_that_blocks_the_next_level():
    r = score.score(SCRIPT, {**FULL, "stakes": [], "signature": []})
    assert r.next_steps()[0].startswith("Stakes")


def test_spoken_text_reads_plain_dialogue_and_old_style_scripts():
    assert score.spoken('# Title\n\nGUEST: "Hi there."\nME: "Great!"\n\nClips: 0:01-0:03\n') == "Hi there.\nGreat!"
    old = '# T\n**Angle:** no\n## Hook\nPicture: me\nSay: "Real words."\n## Recording notes\n- hold it\n'
    assert score.spoken(old) == "Real words."
    assert score.spoken("# One\nfirst\n\n# Version 2\nOne: second\n") == "One: second"


def test_malformed_marks_are_refused_with_the_reason():
    with pytest.raises(SystemExit, match="hooks"):
        score.score(SCRIPT, {"hooks": [{"quote": "use AI", "strength": 9}]})


def test_history_shows_the_change_and_skips_repeats(tmp_path):
    first = score.score(SCRIPT, {**FULL, "stakes": []})
    assert score.record(tmp_path, SCRIPT, first, "claude") is None
    second = score.score(SCRIPT, FULL)
    assert score.record(tmp_path, SCRIPT, second, "claude")["score"] == 80
    score.record(tmp_path, SCRIPT, second, "claude")
    rows = [json.loads(line) for line in (tmp_path / "story_scores.jsonl").read_text().splitlines()]
    assert [r["score"] for r in rows] == [80, 100]


def test_the_judge_prompt_has_the_rubric_the_voice_and_only_the_spoken_words():
    p = score.prompt(SCRIPT, "my voice notes")
    assert "Fortune Teller" in p and "my voice notes" in p and SCRIPT in p


def test_a_cut_is_scored_at_its_real_times():
    slow = [(i * 1.0, w) for i, w in enumerate(SCRIPT.split())]
    r = score.score(slow, FULL)
    assert r.dead and r.total == 96            # a word a second: the filler alone lasts 20 s, and the stake comes after 5 s
    assert score.measure(slow, r, {"ranges": [1, 2, 3], "overlays": []})["cuts and graphics a minute"] == round(120 / (len(slow) - 1 + 1 / 2.6), 1)


def test_the_words_of_a_cut_leave_out_what_was_cut(video_folder):
    from ratchet.pipeline import build
    build(video_folder, "mobile", until="cut")
    words, _ = score.in_cut(video_folder / "edit", "mobile")
    assert [w for _, w in words] == ["Hello", "there.", "This", "works."]
    assert 0 <= words[0][0] < 0.2 and words[2][0] < 1.6    # the 1.5 s gap and the "Um" are gone
    with pytest.raises(SystemExit, match="have mobile"):
        score.in_cut(video_folder / "edit", "desktop")


def test_the_hook_only_counts_quotes_from_the_opening():
    words = score.paced(SCRIPT)
    marks = {"topic": [mark("use AI")], "you": [mark("give them your data", strength=1)], "turn": [mark("two in the afternoon")]}
    assert score.hook.opening(words) == LINES[0]
    points = score.score_hook(words, marks)
    assert (points["topic"], round(points["you"]), points["turn"], points["wait"]) == (25, 8, 0, 0)


def test_confusing_words_cost_the_hook_and_void_that_sentence():
    words = score.paced("I went quiet for days, and not for the reason you think. This is about posting videos every single week, okay.")
    marks = {"topic": [mark("posting videos")], "you": [mark("every single week")],
             "turn": [mark("not for the reason")], "wait": [mark("the reason you think")]}
    before = score.score_hook(words, marks)
    assert sum(before.values()) == 100 and "clarity" not in before          # not checked: scored as it always was
    assert score.score_hook(words, {**marks, "lost": []})["clarity"] == 0
    quiet, week = mark("went quiet", strength=1), mark("okay", strength=1)
    points = score.score_hook(words, {**marks, "lost": [quiet, quiet, mark("not in it", strength=1)]})
    assert points == {"topic": 25, "you": 25, "turn": 0, "wait": 0, "clarity": -15}
    assert sum(score.score_hook(words, {"topic": [mark("posting videos", strength=1)], "lost": [quiet, week]}).values()) == 0
    result = score.score("One two.", {})
    assert "clarity -15" in score.report(result, None, 1, points)
    assert "nothing confusing" in score.report(result, None, 1, {"topic": 25, "clarity": 0.0})
    with pytest.raises(SystemExit, match="always 1"):
        score.score_hook(words, {"lost": [mark("went quiet")]})


def test_a_line_strangers_cannot_follow_costs_the_story_and_earns_nothing():
    lost = [mark("two in the afternoon", strength=1)]
    clear = score.score(SCRIPT, {**FULL, "lost": []})
    assert (clear.total, clear.lost, score.score(SCRIPT, FULL).lost) == (100, [], None)
    r = score.score(SCRIPT, {**FULL, "lost": lost * 2})
    assert r.lost == ["two in the afternoon"] and r.total == round(sum(p.points for p in r.parts)) - score.LOST < 95
    assert any("a stranger is lost" in p for p in r.problems) and r.next_steps()[0].startswith("Clarity (+5)")
    assert score.breakdown(r, None)["story: clarity"] == -5
    assert score.score(SCRIPT, {**FULL, "lost": [mark("use AI", strength=1)]}).total == 100      # in the opening: the hook counts it
    assert score.score(SCRIPT, {"lost": lost}).total == 0
    with pytest.raises(SystemExit, match="always 1"):
        score.score(SCRIPT, {"lost": [mark("The end")]})


def test_flow_names_repeated_openers_and_sentences_of_one_length():
    assert score.flow("") == [] and score.flow("I ran. I ate a whole pizza on my own afterwards. I slept. So I quit the gym for a month or so.") == []
    droning = score.flow("So I ran. " * 5 + "The rest of that week was a much longer story than I expected.")
    assert [d.split(" sentences")[0] for d in droning] == ["5 of 6", "5"] and '"So"' in droning[0]


def test_script_and_cut_keep_separate_histories(tmp_path):
    r = score.score(SCRIPT, FULL)
    score.record(tmp_path, SCRIPT, r, "claude")
    assert score.record(tmp_path, SCRIPT, r, "claude", of="cut mobile", hook=50) is None
