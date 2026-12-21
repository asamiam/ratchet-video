"""ratchet init makes a workspace ratchet finds, with a starter theme and the skill linked; re-running keeps edits."""
from ratchet import workspace
from ratchet.paths import SKILL, find_workspace


def test_init_makes_a_findable_workspace_and_keeps_edits(tmp_path, monkeypatch):
    monkeypatch.delenv("RATCHET_WORKSPACE", raising=False)
    root = workspace.init(tmp_path / "ws")
    assert (root / "theme" / "theme.toml").exists() and (root / "theme" / "THEME.md").exists()
    assert (root / "videos" / "in progress").is_dir() and (root / ".gitignore").exists()
    assert (root / ".claude/skills/ratchet/SKILL.md").resolve() == (SKILL / "SKILL.md").resolve()
    (root / "videos" / "in progress" / "x").mkdir()
    assert find_workspace(root / "videos" / "in progress" / "x") == root
    (root / "lessons.md").write_text("mine")
    workspace.init(root)
    assert (root / "lessons.md").read_text() == "mine"
