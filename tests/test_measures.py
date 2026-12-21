"""Numbers people bring themselves: typed, in a file, or printed by a command."""
import datetime
import sys

import pytest

from ratchet import measures


def test_a_heading_and_extra_columns_are_fine_and_a_repeated_day_adds_up():
    assert measures.parse("day,signups,other\n2026-12-01, 14, x\n\n2026-12-01,1\n2026-12-02,2.5\n") == {"2026-12-01": 15, "2026-12-02": 2.5}


@pytest.mark.parametrize("text,line", [("2026-12-01, 1\noops", 2), ("2026-13-01, 1", 1), ("2026-12-01", 1), ("2026-12-01, nan", 1),
                                       ("2026-12-01, -1", 1)])
def test_a_line_it_cannot_read_is_named(text, line):
    with pytest.raises(ValueError, match=f"line {line}:"):
        measures.parse(text)


def test_typed_numbers_are_kept_and_a_second_paste_updates_only_its_days(tmp_path):
    measures.add("Sales", "2026-12-01, 1\n2026-12-02, 2", tmp_path)
    measures.add("Sales", "2026-12-02, 5", tmp_path)
    [row] = measures.read(tmp_path, {})
    assert row["days"] == {"2026-12-01": 1, "2026-12-02": 5} and (row["first"], row["last"]) == ("2026-12-01", "2026-12-02")


@pytest.mark.parametrize("name", ["../x", "a/b", "", ".hidden", "x" * 61])
def test_a_name_cannot_leave_the_measures_folder(tmp_path, name):
    with pytest.raises(ValueError, match="a name is"):
        measures.add(name, "2026-12-01, 1", tmp_path)
    assert not list(tmp_path.iterdir())


def command(code: str) -> dict:
    return {"measures": {"Visits": f'"{sys.executable}" -c "{code}"'}}


def test_a_command_counts_up_to_the_day_it_ran_and_a_failure_keeps_the_last_good_numbers(tmp_path):
    [row] = measures.read(tmp_path, command("x"))
    assert "No numbers yet" in row["problem"]
    assert measures.refresh(tmp_path, command("print('2026-01-01, 3')")) == []
    [problem] = measures.refresh(tmp_path, command("raise SystemExit('login expired')"))
    assert problem == "Visits: login expired"
    [problem] = measures.refresh(tmp_path, command("print('<html>')"))
    assert "printed no days" in problem
    [row] = measures.read(tmp_path, command("x"))
    assert row["days"] == {"2026-01-01": 3} and row["last"] == datetime.date.today().isoformat()


def test_a_csv_file_from_the_workspace(tmp_path):
    (tmp_path / "sales.csv").write_text("2026-12-01,4\n")
    rows = measures.read(tmp_path, {"measures": {"Sales": "sales.csv", "Other": "none.csv"}})
    assert rows[0]["days"] == {"2026-12-01": 4} and rows[1]["problem"] == "There is no none.csv."


def test_origins_are_kept_and_still_add_up_to_the_day(tmp_path):
    text = "day,visits,from\n2026-12-01, 9, tiktok.com\n2026-12-01, 5, news\n2026-12-02, 2, tiktok.com\n2026-12-03, 4, 17\n"
    assert measures.parse(text) == {"2026-12-01": 14, "2026-12-02": 2, "2026-12-03": 4}
    assert measures.origins(text) == {"tiktok.com": {"2026-12-01": 9, "2026-12-02": 2}, "news": {"2026-12-01": 5}}
    measures.add("Visits", text, tmp_path)
    measures.add("Visits", '2026-12-01, 1, "a, b"', tmp_path)
    [row] = measures.read(tmp_path, {})
    assert row["days"] == {"2026-12-01": 1, "2026-12-02": 2, "2026-12-03": 4}
    assert row["origins"] == {"a, b": {"2026-12-01": 1}, "tiktok.com": {"2026-12-02": 2}}


def test_a_measure_with_a_name_it_cannot_keep_does_not_stop_the_others(tmp_path):
    good = f"{sys.executable} -c \"print('2026-12-01, 3')\""
    problems = measures.refresh(tmp_path, {"measures": {"a/b": good, "Sales": good}})
    assert len(problems) == 1 and problems[0].startswith("a/b:")
    assert (tmp_path / ".ratchet" / "measures" / "Sales.csv").exists()
