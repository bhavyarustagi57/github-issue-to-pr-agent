from __future__ import annotations

import importlib
from pathlib import Path
from types import ModuleType

import pytest


def reader(monkeypatch: pytest.MonkeyPatch, root: Path) -> ModuleType:
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / "image"))
    paths = importlib.import_module("apply_proposal")
    monkeypatch.setattr(paths, "ROOT", root)
    return importlib.import_module("workspace_read")


def test_read_reflects_current_workspace_and_deterministic_lineage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = reader(monkeypatch, tmp_path)
    target = tmp_path / "value.js"
    target.write_text("before", encoding="utf-8")
    request = {"manifest": ["value.js", "new.js"], "selected": ["value.js", "new.js"]}
    first = module.read_workspace(request)
    assert first == module.read_workspace(request)
    target.write_text("after", encoding="utf-8")
    second = module.read_workspace(request)
    assert first["digest"] != second["digest"]
    assert second["files"][1]["content"] == "after"
    assert second["files"][0]["blob_sha"] is None


@pytest.mark.parametrize(
    "path", ["../escape", "/escape", "C:/escape", "\\\\server\\escape", "a//b"]
)
def test_workspace_reads_reject_escapes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    module = reader(monkeypatch, tmp_path)
    with pytest.raises(SystemExit):
        module.read_workspace({"manifest": [path], "selected": [path]})


def test_read_byte_and_file_count_bounds(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module = reader(monkeypatch, tmp_path)
    (tmp_path / "large.js").write_bytes(b"x" * 16385)
    with pytest.raises(SystemExit):
        module.read_workspace({"manifest": ["large.js"], "selected": ["large.js"]})
    paths = [f"file-{index}" for index in range(13)]
    with pytest.raises(SystemExit):
        module.read_workspace({"manifest": paths, "selected": paths})


def test_read_symlinks_fail_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    module = reader(monkeypatch, tmp_path)
    monkeypatch.setattr(Path, "is_symlink", lambda self: self.name == "linked")
    with pytest.raises(SystemExit):
        module.read_workspace({"manifest": ["linked/value.js"], "selected": []})
