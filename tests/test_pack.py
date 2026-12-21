from ratchet.pack import group_into_phrases, render_markdown


def word(text, start, end, speaker="speaker_0", kind="word"):
    return {"text": text, "start": start, "end": end, "speaker_id": speaker, "type": kind}


def test_phrases_break_on_silence_and_on_a_new_speaker():
    words = [word("Hi", 0, 0.2), word(",", 0.2, 0.2), word("you", 0.3, 0.5), word("Later", 1.2, 1.5), word("Yes", 1.6, 1.8, "speaker_1")]
    got = group_into_phrases(words)
    assert [(p["text"], p["start"], p["end"]) for p in got] == [("Hi, you", 0, 0.5), ("Later", 1.2, 1.5), ("Yes", 1.6, 1.8)]


def test_audio_events_are_bracketed_and_empty_takes_say_so():
    assert group_into_phrases([word("laughs", 0, 1, kind="audio_event")])[0]["text"] == "(laughs)"
    assert "_no speech detected_" in render_markdown([("a", 0.0, [])], 0.5)
