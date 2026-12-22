"""The dashboard server on a tiny real workspace: what it shows, what it saves, and what it refuses."""
import http.client
import json
import socket
import threading

import pytest

from ratchet import dashboard, library, notes, pipeline, project, script
from ratchet.dashboard import ladder
from ratchet.web import listen


@pytest.fixture
def site(video_folder, tmp_path, monkeypatch):
    """A running dashboard over a workspace with one cut (not rendered) video; returns ask(method, path, ...)."""
    home = tmp_path / "videos" / "in progress"
    home.mkdir(parents=True)
    folder = video_folder.rename(home / video_folder.name)
    pipeline.cut(folder, "mobile")
    everything = library.videos
    monkeypatch.setattr(dashboard, "videos", lambda root=tmp_path: everything(tmp_path))
    monkeypatch.setattr(library, "videos", lambda root=tmp_path: everything(tmp_path))
    monkeypatch.setattr(dashboard, "CACHE", tmp_path / ".ratchet")
    monkeypatch.setitem(dashboard.GETS, "/api/overview", lambda q: dashboard.overview(tmp_path))
    monkeypatch.setattr(project, "IN_PROGRESS", home)
    server = listen(dashboard.Dashboard, 0)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def ask(method, path, data=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", server.server_port)
        kind = {"Content-Type": "application/json"} if method == "POST" else {}
        body = data if data is None or isinstance(data, bytes) else json.dumps(data)
        c.request(method, path, body, {**kind, **{k.replace("_", "-"): v for k, v in headers.items()}})
        r = c.getresponse()
        raw = r.read()
        return r.status, json.loads(raw) if r.headers["Content-Type"] == "application/json" else raw
    ask.port, ask.edit, ask.render = server.server_port, folder / "edit", lambda: pipeline.build(folder, "mobile")
    yield ask
    server.shutdown()


def test_the_ladder_stops_at_the_first_weak_rung_and_marks_strong_ones_above_it_as_waiting():
    parts = {"story: facts": 13, "story: hooks": 7, "story: stakes": 13, "story: arcs and loops": 3, "story: signature": 16}
    assert [r["state"] for r in ladder(parts, 1)] == ["reached", "next", "waits", "short", "waits"]


def test_a_video_its_lines_film_and_frames(site):
    site.render()
    code, seen = site("GET", "/api/overview")
    [v] = seen["videos"]
    assert code == 200 and (v["name"], v["ver"], v["score"], v["posted"]) == ("Test", "mobile", None, None)
    code, e = site("GET", "/api/video?video=Test&ver=mobile")
    assert [line["name"] for line in e["lines"]] == ["hook", "payoff"] and e["rendered"] and e["problem"] is None
    assert [w[0] for w in e["lines"][0]["words"]] == ["Hello", "there."]
    assert site("GET", e["lines"][0]["imgs"][0])[1][:2] == b"\xff\xd8"
    code, part = site("GET", e["film"], Range="bytes=4-7")
    assert code == 206 and part == b"ftyp"
    [clip, _] = site("GET", "/api/clips")[1]
    assert clip["said"] == "Hello there."


def test_edits_are_saved_beside_the_spec_and_can_be_undone(site):
    page = site.edit / "page_mobile.json"
    code, r = site("POST", "/api/changes", {"video": "Test", "ver": "mobile", "changes": {"order": ["payoff", "hook"], "notes": {"": "faster"}}})
    assert code == 200 and list(r["now"]) == ["payoff", "hook"]
    assert not site("GET", "/api/video?video=Test&ver=mobile")[1]["rendered"]
    code, r = site("POST", "/api/changes", {"video": "Test", "ver": "mobile", "changes": {"removed": ["hook", "payoff"]}})
    assert code == 400 and "every line" in r["error"] and json.loads(page.read_text())["order"] == ["payoff", "hook"]
    site("POST", "/api/changes", {"video": "Test", "ver": "mobile", "changes": {}})
    assert not page.exists()


def test_reusing_a_clip_and_the_page_cannot_invent_one(site):
    assert site("POST", "/api/reuse", {"video": "Test", "ver": "mobile", "from": "Test", "from_ver": "mobile", "n": 1})[1] == {"added": "reuse_1"}
    e = site("GET", "/api/video?video=Test&ver=mobile")[1]
    assert e["problem"] is None and [line["name"] for line in e["lines"]] == ["hook", "payoff", "reuse_1"] == list(e["now"])
    assert site("GET", e["lines"][2]["imgs"][2])[1][:2] == b"\xff\xd8"
    mine = {"order": ["hook", "made_up"], "reused": {"made_up": {"video": "Test", "ranges": [{"source": "/etc/passwd", "start": 0, "end": 1}]}}}
    site("POST", "/api/changes", {"video": "Test", "ver": "mobile", "changes": mine})
    assert "reused" not in json.loads((site.edit / "page_mobile.json").read_text())


@pytest.mark.parametrize("path", ["/../../ratchet.toml", "/film?video=../x&ver=mobile", "/film?video=Test&ver=../../x",
                                  "/frame?video=Test&ver=mobile&source=/etc/passwd&t=0", "/nothing", "/api/nothing"])
def test_only_its_own_files_are_served(site, path):
    assert site("GET", path)[0] == 404


def test_an_updated_page_is_never_mixed_with_a_cached_one(site):
    c = http.client.HTTPConnection("127.0.0.1", site.port)
    c.request("GET", "/lib.js")
    assert c.getresponse().headers["Cache-Control"] == "no-cache"


def test_other_websites_cannot_use_it(site):
    assert site("GET", "/api/overview", Host="evil.example")[0] == 403
    assert site("POST", "/api/changes", {}, Origin="http://evil.example")[0] == 403
    assert site("POST", "/api/new", {"topic": "x"}, Content_Type="text/plain")[0] == 404


@pytest.mark.parametrize("topic", ["../up", "--publish", "", "a/b", None])
def test_a_new_video_needs_a_plain_name(site, topic):
    assert site("POST", "/api/new", {"topic": topic})[0] == 400


def test_sent_notes_reach_whoever_listens_once(site, tmp_path):
    ask = {"video": "Test", "ver": "mobile"}
    assert site("POST", "/api/send", ask)[0] == 400
    site("POST", "/api/changes", {**ask, "changes": {"order": ["payoff", "hook"], "notes": {"": "faster", "hook": "too slow"}}})
    assert site("POST", "/api/send", ask)[1] == {"listening": False, "notes": 2}
    (tmp_path / ".ratchet" / notes.LISTENER).touch()
    assert site("POST", "/api/send", ask)[1]["listening"]
    text = notes.take(tmp_path / ".ratchet")
    assert text.count("Notes on Test") == 1 and "- whole video: faster" in text and "order: payoff, hook" in text
    assert "- clip 2 [hook" in text and '"Hello there.": too slow' in text
    assert notes.take(tmp_path / ".ratchet") == ""


def drop(site, name, data=b"film", kind="footage", **headers):
    path = f"/api/upload?video=Test&kind={kind}&modified=1000000000000&name={name}"
    return site("POST", path, data, **{"Content_Type": "application/octet-stream", **headers})


def test_dropped_files_land_in_their_folder_and_never_replace_one(site):
    home = site.edit.parent
    before = {p.name: p.read_bytes() for p in (home / "footage").iterdir()}
    assert drop(site, "new.MOV")[1] == {"kind": "footage", "name": "new.MOV"}
    assert drop(site, "new.MOV", b"other")[1]["name"] == "new 2.MOV"
    assert drop(site, "me.png")[1] == {"kind": "resources", "name": "me.png"}
    assert (home / "footage" / "new.MOV").read_bytes() == b"film" and (home / "footage" / "new.MOV").stat().st_mtime == 1_000_000_000
    assert {n: (home / "footage" / n).read_bytes() for n in before} == before
    assert "new 2.MOV" in [f["name"] for f in site("GET", "/api/files?video=Test")[1]["footage"]]


@pytest.mark.parametrize("name", ["..%2Fx.mov", "x.sh", ".x.mov", "", "a%5Cb.mov"])
def test_a_dropped_file_cannot_leave_its_folder_or_be_a_program(site, name):
    seen = sorted(site.edit.parent.rglob("*"))
    assert drop(site, name)[0] == 400 and drop(site, "x.mov", kind="edit")[0] == 400
    assert drop(site, "x.mov", Origin="http://evil.example")[0] == 403 and drop(site, "x.mov", Content_Type="text/plain")[0] == 404
    assert sorted(site.edit.parent.rglob("*")) == seen


def test_a_new_video_starts_empty_and_a_name_is_used_once(site):
    assert site("POST", "/api/new", {"topic": "Fresh"})[1] == {"name": "Fresh"}
    page = site("GET", "/api/script?video=Fresh")[1]
    assert page["code"]         # an open page reloads itself when this changes
    assert (page["parts"], page["score"], page["before"], page["chat"]) == ([], None, None, [])
    assert site("POST", "/api/new", {"topic": "fresh"})[0] == 400


def test_writing_a_script_with_claude(site, tmp_path):
    """The user writes, asks; Claude scores, suggests and rewrites; the user can go back. Neither overwrites the other unseen."""
    me = [{"who": "me", "section": "Hook", "text": "I quit paper."}, {"who": "video", "section": "", "text": "(notes on a wall)"}]
    base = site("GET", "/api/script?video=Test")[1]["base"]
    assert site("POST", "/api/script", {"video": "Test", "parts": me, "base": base})[1]["saved"]
    file = site.edit.parent / "script.md"
    assert file.read_text() == "# Test\n\n[me, Hook] I quit paper.\n\n[video] (notes on a wall)\n"
    site("POST", "/api/say", {"video": "Test", "text": "Is it any good?"})
    assert site("GET", "/api/script?video=Test")[1]["waiting"]
    heard = notes.take(tmp_path / ".ratchet")
    assert "Is it any good?" in heard and str(file) in heard
    file.write_text("# Test\n\n[me, Hook] I quit paper. Mostly.\n")
    (site.edit / "script_notes.json").write_text('[{"quote": "Mostly.", "say": "weak", "better": null}]')
    (site.edit / "visuals.json").write_text('[{"quote": "Mostly.", "kind": "clip", "show": "a cat"}]')
    script.say(site.edit, "claude", "Yes.")
    page = site("GET", "/api/script?video=Test")[1]
    assert page["visuals"][0]["show"] == "a cat"
    assert not page["waiting"] and [m["who"] for m in page["chat"]] == ["me", "claude"] and page["before"]["parts"] == me
    late = {"video": "Test", "parts": me[:1], "base": base}
    assert not site("POST", "/api/script", late)[1]["saved"] and "Mostly" in file.read_text()
    assert site("GET", "/api/script?video=Test")[1]["before"]["parts"] == me[:1]
    assert site("POST", "/api/script", {**late, "replace": True})[1]["saved"]
    assert "Mostly" in site("GET", "/api/script?video=Test")[1]["before"]["parts"][0]["text"]
    site("POST", "/api/say", {"video": "Test", "text": "I like this, but shorter.", "about": page["suggestions"][0]})
    heard = notes.take(tmp_path / ".ratchet")
    assert "I like this, but shorter." in heard and '"quote": "Mostly."' in heard
    assert site("GET", "/api/script?video=Test")[1]["chat"][-1]["about"] == page["suggestions"][0]
    assert site("POST", "/api/say", {"video": "Test", "text": "x", "about": {"quote": 5}})[0] == 400
    site("POST", "/api/say", {"video": "Test", "text": "Move this up.", "about": {"quote": "I quit paper."}})
    assert '(about these words, which they selected: "I quit paper.")\nMove this up.' in notes.take(tmp_path / ".ratchet")
    site("POST", "/api/dismiss", {"video": "Test", "suggestion": page["suggestions"][0]})
    assert site("GET", "/api/script?video=Test")[1]["suggestions"] == []


def test_what_is_on_screen_can_be_changed_from_the_page(site):
    cat, dog = ({"quote": q, "kind": "clip", "show": q} for q in ("cat", "dog"))

    def send(*changes):
        page = site("GET", "/api/script?video=Test")[1]
        body = {"video": "Test", "parts": page["parts"], "base": page["base"], "visuals": [{"was": was, "now": now} for was, now in changes]}
        return site("POST", "/api/script", body)[0]

    def kept():
        return site("GET", "/api/script?video=Test")[1]["visuals"]

    assert send((None, cat), (None, dog)) == 200 and kept() == [cat, dog]
    mine = {**cat, "kind": "animation"}
    assert send((cat, mine)) == 200 and kept() == [mine, dog]
    assert send((cat, {**cat, "show": "late"})) == 200 and [v["show"] for v in kept()] == ["late", "dog"]     # reworded meanwhile
    assert send((dog, None)) == 200 and len(kept()) == 1
    assert send((dog, None)) == 200 and len(kept()) == 1
    assert send((None, {**dog, "kind": "x"})) == 400 and len(kept()) == 1


def test_the_script_and_the_cut_know_where_they_meet(site, tmp_path):
    (site.edit.parent / "script.md").write_text("# Test\n\n[me, Hook] Well, hello there.\n\n[me] Not filmed yet.\n")
    shown = [{"quote": q, "kind": "animation", "show": q} for q in ("hello", "Not filmed")]
    (site.edit / "visuals.json").write_text(json.dumps(shown))
    page = site("GET", "/api/script?video=Test")[1]
    hook, payoff = page["cut"]["lines"]
    assert (hook["name"], hook["quote"], hook["visuals"]) == ("hook", "hello there", ["hello"]) and payoff["quote"] is None
    kind, name = hook["file"].split("/")
    assert name in [f["name"] for f in page["files"][kind]]
    ask = {"video": "Test", "ver": "mobile"}
    assert site("GET", "/api/video?video=Test&ver=mobile")[1]["lines"][0]["visuals"] == shown[:1]
    site("POST", "/api/changes", {**ask, "changes": {"notes": {"hook": "make it red"}}})
    site("POST", "/api/send", ask)
    heard = notes.take(tmp_path / ".ratchet")
    assert json.dumps(shown[0]) in heard and "Not filmed" not in heard


def test_a_clip_is_placed_by_its_words_wherever_it_moved():
    parts = script.parse("[me] One two three four five.\n\n[me] It’s 1,000 views. Six seven eight nine.\n")
    shown = [{"quote": "1,000 views"}, {"quote": "gone"}]
    late, early, other = script.along(["um it's 1000 views six seven eight", "one two three four", "nothing alike here"], parts, shown)
    assert late == {"quote": "It’s 1,000 views. Six seven eight", "visuals": shown[:1]}
    assert early == {"quote": "One two three four", "visuals": []} and other == {"quote": None, "visuals": []}


def test_a_file_of_a_video_can_be_looked_at_but_nothing_else(site):
    [film] = site("GET", "/api/files?video=Test")[1]["footage"]
    at = f"video=Test&kind=footage&name={film['name']}"
    assert site("GET", f"/still?{at}")[1][:2] == b"\xff\xd8" and site("GET", f"/file?{at}", Range="bytes=4-7")[0] == 206
    (site.edit.parent / "footage" / "x.html").write_text("<script>")
    for bad in ("kind=footage&name=x.html", "kind=footage&name=../script.md", "kind=edit&name=video.py", "kind=footage&name="):
        assert site("GET", f"/file?video=Test&{bad}")[0] == 404 == site("GET", f"/still?video=Test&{bad}")[0]


def test_every_kept_version_of_the_script_can_be_read(site):
    for text in ("[me] First.", "[me] Second."):
        script.snapshot(site.edit.parent, text)
    assert [v["parts"][0]["text"] for v in site("GET", "/api/versions?video=Test")[1]] == ["First.", "Second."]


def test_clearing_a_mark_leaves_the_others(site):
    a, b = ({"quote": q, "strength": 1, "why": "x"} for q in ("I quit", "paper"))
    story = site.edit / "story.json"
    assert site("POST", "/api/clear", {"video": "Test", "mark": {"kind": "facts", **a}})[0] == 200 and not story.exists()
    story.write_text(json.dumps({"judge": "claude", "facts": [a, b], "hooks": [a], "hook": {"topic": [a, b]}}))
    site("POST", "/api/clear", {"video": "Test", "mark": {"kind": "facts", **a}})
    site("POST", "/api/clear", {"video": "Test", "mark": {"kind": "topic", **b}})
    assert json.loads(story.read_text()) == {"judge": "claude", "facts": [b], "hooks": [a], "hook": {"topic": [a]}}


@pytest.mark.parametrize("parts", [None, [{"who": "you", "section": "", "text": "x"}], [{"who": "me", "text": "x"}], ["x"]])
def test_a_malformed_script_is_refused(site, parts):
    assert site("POST", "/api/script", {"video": "Test", "parts": parts, "base": "", "replace": True})[0] == 400
    assert not (site.edit.parent / "script.md").exists()


def test_a_page_may_ask_for_many_files_at_once(site):
    """Connections wait their turn instead of being refused, even while the server is too busy to accept any."""
    waiting = [socket.create_connection(("127.0.0.1", site.port), timeout=5) for _ in range(60)]
    for s in waiting:
        s.sendall(b"GET /lib.js HTTP/1.0\r\nHost: localhost\r\n\r\n")
    assert all(s.recv(15) == b"HTTP/1.0 200 OK" for s in waiting)
