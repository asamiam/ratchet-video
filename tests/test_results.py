import json

import pytest

from ratchet import results


def row(video, platform, views, stayed=None):
    return {"video": video, "platform": platform, "views": str(views), "curve": f"0:100 3:{stayed} 60:5" if stayed else ""}


def test_results_are_compared_within_a_platform_not_across():
    rows = [row("a", "Big", 1000), row("b", "Big", 2000), row("c", "Big", 4000),
            row("a", "Small", 10), row("b", "Small", 20), row("c", "Small", 40), row("a", "New", 9e9)]
    assert results.against_platform(rows, results.views) == pytest.approx({"a": 0.5, "b": 1.0, "c": 2.0})


def test_hold_is_the_share_of_starters_left_at_three_seconds():
    assert results.hold({"curve": "3:54 0:108 60:5"}) == 50
    assert results.hold({"curve": "0:100 30:20"}) is None
    assert results.hold({}) is None


def test_a_perfect_match_is_still_likely_luck_with_four_videos_but_not_with_seven():
    assert results.match([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx((1, 2 / 24))
    assert results.match(list(range(7)), list(range(7)))[1] < 0.001
    assert results.match([1, 1, 1, 1], [1, 2, 3, 4]) is None
    assert results.match([1, 2, 3], [1, 2, 3]) is None


def test_the_table_uses_the_latest_score_of_the_cut(tmp_path):
    for i, name in enumerate("abcd"):
        edit = tmp_path / "videos" / "published" / f"2026-01-0{i + 1} {name}" / "edit"
        edit.mkdir(parents=True)
        lines = [{"score": 5, "level": 0}, {"score": 60 + i, "of": "cut mobile", "hook": 30 + i, "measured": {"seconds": 50}}, {"score": 1}]
        (edit / "story_scores.jsonl").write_text("\n".join(map(json.dumps, lines)))
    judged = results.scores(tmp_path)
    assert judged["b"] == {"hook": 31, "story": 61, "seconds": 50}
    text = results.table([row(n, "P", 100 * (i + 1), 40 + i) for i, n in enumerate("abcd")], judged)
    assert "+1.00 (8% luck, 4)" in text


def test_halfway_counts_only_the_viewers_the_hook_kept():
    assert results.halfway({"curve": "0:100 3:50 30:20 60:5"}) == 40
    assert results.halfway({"curve": "0:100 3:50 60:5"}) is None      # no point near the middle
    assert results.halfway({}) is None


def test_each_part_of_a_score_is_checked_on_its_own(tmp_path):
    for i, name in enumerate("abcd"):
        edit = tmp_path / "videos" / "published" / f"2026-01-0{i + 1} {name}" / "edit"
        edit.mkdir(parents=True)
        (edit / "story_scores.jsonl").write_text(json.dumps({"score": 50, "level": 0, "parts": {"story: stakes": i}}))
    text = results.table([row(n, "P", 100 * (i + 1)) for i, n in enumerate("abcd")], results.scores(tmp_path))
    assert "+1.00" in next(line for line in text.splitlines() if line.startswith("story: stakes"))
