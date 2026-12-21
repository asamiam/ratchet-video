from pathlib import Path


from ratchet.storyboard import clip_rows


def test_clip_rows_offsets_and_sound_warnings():
    edl = {"ranges": [{"source": "A", "start": 0, "end": 2}, {"source": "A", "start": 2, "end": 4, "speed": 2},
                      {"source": "A", "start": 6, "end": 8}]}
    rows = clip_rows(edl, Path("/nonexistent"), "30", lambda s, t: t in (4, 6))
    assert [r["n"] for r in rows] == [1, 2, 3]
    assert [round(r["out"], 3) for r in rows] == [0, 2, 3] and abs(rows[1]["len"] - 1) < 1e-9
    assert rows[0]["warn"] == [] and rows[1]["warn"] == ["end cuts off sound"], rows  # 2->2 contiguous: no check
    assert rows[2]["warn"] == ["start cuts into sound"], rows
