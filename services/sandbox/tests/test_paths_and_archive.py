from __future__ import annotations

import hashlib
import io
import tarfile
import uuid

import pytest
from conftest import source_archive
from issue_pr_sandbox.archive import sanitize_source_archive
from issue_pr_sandbox.contracts import SandboxIdentity, SandboxPolicy
from issue_pr_sandbox.errors import SandboxError
from issue_pr_sandbox.paths import SandboxWorkspace, normalize_workspace_path


def identity_for(archive: bytes) -> SandboxIdentity:
    return SandboxIdentity(
        session_id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        repository_id=uuid.uuid4(),
        preparation_id=uuid.uuid4(),
        base_branch="main",
        base_sha="a" * 40,
        source_archive_sha256=hashlib.sha256(archive).hexdigest(),
    )


@pytest.mark.parametrize(
    "path",
    [
        "",
        ".",
        "..",
        "//server/share/file",
        "src/cafe\u0301.ts",
        "../secret",
        "src/../../secret",
        "/etc/passwd",
        "C:/Windows/system.ini",
        "C:\\Windows\\system.ini",
        "\\\\server\\share\\file",
        "src//file.ts",
        "src/./file.ts",
        "src/%2e%2e/secret",
        "src/%2Fsecret",
        "src/\x00file",
        "src/file.ts/",
    ],
)
def test_hostile_workspace_paths_are_rejected(path: str) -> None:
    with pytest.raises(SandboxError):
        normalize_workspace_path(path)


def test_workspace_maps_only_normalized_paths_under_owned_root() -> None:
    archive = source_archive()
    workspace = SandboxWorkspace(identity_for(archive))

    assert workspace.writable_path("src/index.ts") == "/workspace/work/src/index.ts"
    assert (
        workspace.writable_path(".config/settings.json") == "/workspace/work/.config/settings.json"
    )


def test_archive_is_rebuilt_with_bounded_regular_entries() -> None:
    raw = source_archive({"src/index.ts": b"export const value = 1;\n"})
    sanitized = sanitize_source_archive(raw, SandboxPolicy())

    assert sanitized.file_count == 1
    assert sanitized.uncompressed_bytes == 24
    assert sanitized.digest == hashlib.sha256(sanitized.archive).hexdigest()
    with tarfile.open(fileobj=io.BytesIO(sanitized.archive), mode="r:") as archive:
        member = archive.getmember("src/index.ts")
        assert member.isreg()
        assert member.uid == 0
        assert member.mtime == 0


@pytest.mark.parametrize("kind", [tarfile.SYMTYPE, tarfile.LNKTYPE])
def test_archive_rejects_symlink_and_hardlink_entries(kind: bytes) -> None:
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w") as archive:
        info = tarfile.TarInfo("escape")
        info.type = kind
        info.linkname = "../../host"
        archive.addfile(info)

    with pytest.raises(SandboxError):
        sanitize_source_archive(output.getvalue(), SandboxPolicy())


def test_archive_rejects_traversal_and_per_file_limit() -> None:
    with pytest.raises(SandboxError):
        sanitize_source_archive(source_archive({"../escape": b"x"}), SandboxPolicy())
    with pytest.raises(SandboxError):
        sanitize_source_archive(
            source_archive({"large.bin": b"x" * 2_048}),
            SandboxPolicy(source_file_bytes=1_024),
        )
