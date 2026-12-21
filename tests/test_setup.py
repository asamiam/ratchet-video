"""Installing: broken downloads are never kept, and a missing tool is named with its fix."""
import hashlib

import pytest

from ratchet import models, setup


def test_a_download_is_kept_only_with_the_right_checksum(tmp_path):
    src = tmp_path / "src"
    src.write_bytes(b"weights")
    good = hashlib.sha256(b"weights").hexdigest()
    with pytest.raises(RuntimeError, match="checksum"):
        models.fetch(src.as_uri(), tmp_path / "m" / "a.onnx", "0" * 64)
    assert list((tmp_path / "m").iterdir()) == []
    assert models.fetch(src.as_uri(), tmp_path / "m" / "a.onnx", good).read_bytes() == b"weights"


def test_missing_tools_are_named(monkeypatch):
    monkeypatch.setattr(setup.shutil, "which", lambda tool: None)
    assert [p.split()[0] for p in setup.tool_problems()] == ["ffmpeg", "ffprobe", "node", "npx", "pandoc"]


def test_this_environment_has_every_tool():
    assert setup.tool_problems() == []
