from __future__ import annotations

import hashlib
import io
import json
import tarfile
import uuid
from pathlib import Path

import pytest
from conftest import source_archive
from issue_pr_sandbox.image_bootstrap import (
    BootstrapInputError,
    bootstrap_identity,
    bootstrap_source,
)


def test_source_bootstrap_extracts_only_into_fixed_root(tmp_path: Path) -> None:
    root = tmp_path / "source"
    root.mkdir()
    archive = source_archive({"src/index.py": b"value = 1\n"})

    digest = bootstrap_source(
        io.BytesIO(archive),
        root=root,
        archive_limit=len(archive),
        file_limit=1_024,
        file_count_limit=1,
    )

    assert digest == hashlib.sha256(archive).hexdigest()
    assert (root / "src" / "index.py").read_bytes() == b"value = 1\n"
    assert list(tmp_path.iterdir()) == [root]


def test_source_bootstrap_rejects_path_escape_without_writing_control_metadata(
    tmp_path: Path,
) -> None:
    root = tmp_path / "source"
    control = tmp_path / "control"
    root.mkdir()
    control.mkdir()
    archive = _archive_with_path("../control/identity.json", b"forged")

    with pytest.raises(BootstrapInputError):
        bootstrap_source(
            io.BytesIO(archive),
            root=root,
            archive_limit=len(archive),
            file_limit=1_024,
            file_count_limit=1,
        )

    assert list(control.iterdir()) == []


def test_source_bootstrap_rejects_input_beyond_transport_limit(tmp_path: Path) -> None:
    root = tmp_path / "source"
    root.mkdir()
    archive = source_archive()

    with pytest.raises(BootstrapInputError):
        bootstrap_source(
            io.BytesIO(archive),
            root=root,
            archive_limit=len(archive) - 1,
            file_limit=1_024,
            file_count_limit=1,
        )


def test_identity_bootstrap_writes_only_canonical_fixed_metadata(tmp_path: Path) -> None:
    root = tmp_path / "control"
    root.mkdir()
    payload = _identity_payload()

    digest = bootstrap_identity(io.BytesIO(payload), root=root)

    assert digest == hashlib.sha256(payload).hexdigest()
    assert (root / "identity.json").read_bytes() == payload
    assert [path.name for path in root.iterdir()] == ["identity.json"]


@pytest.mark.parametrize(
    "payload",
    [
        b"not-json",
        json.dumps({"destination": "/workspace/work/forged"}).encode(),
    ],
)
def test_identity_bootstrap_rejects_malformed_or_destination_controlled_input(
    payload: bytes,
    tmp_path: Path,
) -> None:
    root = tmp_path / "control"
    root.mkdir()

    with pytest.raises(BootstrapInputError):
        bootstrap_identity(io.BytesIO(payload), root=root)

    assert list(root.iterdir()) == []


def _archive_with_path(path: str, content: bytes) -> bytes:
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w") as archive:
        info = tarfile.TarInfo(path)
        info.size = len(content)
        archive.addfile(info, io.BytesIO(content))
    return output.getvalue()


def _identity_payload() -> bytes:
    value = {
        "schema_version": 1,
        "session_id": str(uuid.uuid4()),
        "run_id": str(uuid.uuid4()),
        "repository_id": str(uuid.uuid4()),
        "preparation_id": str(uuid.uuid4()),
        "base_branch": "main",
        "base_sha": "a" * 40,
        "source_archive_sha256": "b" * 64,
        "workspace_digest": "c" * 64,
    }
    return json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
