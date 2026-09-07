from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import sys
import uuid
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

SCRIPT = Path(__file__).parents[1] / "image" / "apply_proposal.py"


def load_script() -> ModuleType:
    spec = importlib.util.spec_from_file_location("sandbox_apply_proposal_test", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def blob_sha(content: bytes) -> str:
    return hashlib.sha1(b"blob " + str(len(content)).encode() + b"\0" + content).hexdigest()


def run_proposal(
    monkeypatch: pytest.MonkeyPatch,
    root: Path,
    operations: list[dict[str, object]],
) -> None:
    module = load_script()
    session_id = uuid.uuid4()
    run_id = uuid.uuid4()
    monkeypatch.setattr(module, "ROOT", root)
    monkeypatch.setenv("SANDBOX_SESSION_ID", str(session_id))
    monkeypatch.setenv("SANDBOX_RUN_ID", str(run_id))
    monkeypatch.setenv("SANDBOX_BASE_SHA", "a" * 40)
    payload = json.dumps(
        {
            "identity": {
                "session_id": str(session_id),
                "run_id": str(run_id),
                "base_sha": "a" * 40,
            },
            "operations": operations,
        }
    ).encode()
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(payload)))
    module.main()


def test_full_file_add_modify_delete_apply_after_complete_prevalidation(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = b"old\n"
    deleted = b"delete\n"
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "old.txt").write_bytes(old)
    (tmp_path / "src" / "delete.txt").write_bytes(deleted)

    run_proposal(
        monkeypatch,
        tmp_path,
        [
            {
                "kind": "MODIFY",
                "path": "src/old.txt",
                "base_blob_sha": blob_sha(old),
                "replacement": "new\n",
            },
            {
                "kind": "ADD",
                "path": "src/added.txt",
                "base_blob_sha": None,
                "replacement": "added\n",
            },
            {
                "kind": "DELETE",
                "path": "src/delete.txt",
                "base_blob_sha": blob_sha(deleted),
                "replacement": None,
            },
        ],
    )

    assert (tmp_path / "src" / "old.txt").read_text() == "new\n"
    assert (tmp_path / "src" / "added.txt").read_text() == "added\n"
    assert not (tmp_path / "src" / "delete.txt").exists()


def test_invalid_later_operation_leaves_earlier_target_unchanged(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    old = b"old\n"
    target = tmp_path / "old.txt"
    target.write_bytes(old)

    with pytest.raises(SystemExit):
        run_proposal(
            monkeypatch,
            tmp_path,
            [
                {
                    "kind": "MODIFY",
                    "path": "old.txt",
                    "base_blob_sha": blob_sha(old),
                    "replacement": "new\n",
                },
                {
                    "kind": "DELETE",
                    "path": "missing.txt",
                    "base_blob_sha": "b" * 40,
                    "replacement": None,
                },
            ],
        )

    assert target.read_bytes() == old


@pytest.mark.parametrize(
    "path", ["../escape.txt", "/escape.txt", "C:/escape.txt", "\\\\server\\share", "./a", "a//b"]
)
def test_invalid_paths_fail_closed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    with pytest.raises(SystemExit):
        run_proposal(
            monkeypatch,
            tmp_path,
            [
                {
                    "kind": "ADD",
                    "path": path,
                    "base_blob_sha": None,
                    "replacement": "escape",
                }
            ],
        )
    assert not (tmp_path.parent / "escape.txt").exists()


@pytest.mark.parametrize("field", ["run_id", "session_id", "base_sha"])
def test_identity_mismatch_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, field: str
) -> None:
    module = load_script()
    monkeypatch.setattr(module, "ROOT", tmp_path)
    identity = {"run_id": "run", "session_id": "session", "base_sha": "a" * 40}
    for key, value in identity.items():
        monkeypatch.setenv(f"SANDBOX_{key.upper()}", value)
    identity[field] = "wrong"
    payload = json.dumps({"identity": identity, "operations": []}).encode()
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(payload)))
    with pytest.raises(SystemExit):
        module.main()
    assert list(tmp_path.iterdir()) == []


def test_dangling_symlink_is_rejected_without_following_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    module = load_script()
    monkeypatch.setattr(module, "ROOT", tmp_path)
    # Controlled path metadata avoids requiring Windows symlink privileges.
    monkeypatch.setattr(Path, "is_symlink", lambda self: self.name == "linked")
    with pytest.raises(SystemExit):
        module.target_for(module.normalized_path("linked/file.txt"))
