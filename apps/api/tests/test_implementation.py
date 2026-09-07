import hashlib
import io
import tarfile
from typing import cast

import pytest
from pydantic import ValidationError

from app.implementation.contracts import DiscoveredCommand, DiscoveryResult
from app.implementation.handler import _build_source_archive
from app.repository_intelligence.contracts import RepositorySnapshotEntry, RepositorySnapshotTree
from app.repository_intelligence.github_source import GitHubRepositorySnapshotSource


@pytest.mark.parametrize(
    "argv",
    [["sh", "-c", "npm test"], ["node", "-e", "process.exit(0)"], ["npm", "test", "--unsafe"]],
)
def test_worker_execution_contract_rejects_undiscovered_argv(argv: list[str]) -> None:
    with pytest.raises(ValidationError):
        DiscoveredCommand.model_validate(
            {"kind": "TEST", "argv": argv, "cwd": ".", "classification": "SAFE_DEFAULT"}
        )


def test_worker_execution_contract_rejects_install_policy_downgrade() -> None:
    with pytest.raises(ValidationError):
        DiscoveredCommand.model_validate(
            {"kind": "INSTALL", "argv": ["npm", "ci"], "cwd": ".", "classification": "SAFE_DEFAULT"}
        )


def test_worker_discovery_rejects_mixed_managers() -> None:
    with pytest.raises(ValidationError):
        DiscoveryResult.model_validate(
            {
                "package_manager": "npm",
                "evidence": ["lockfile:package-lock.json"],
                "commands": [
                    {
                        "kind": "TEST",
                        "argv": ["pnpm", "run", "test"],
                        "cwd": ".",
                        "classification": "SAFE_DEFAULT",
                    }
                ],
            }
        )


class SnapshotFixture:
    def __init__(self, *, bad_digest: bool = False, mode: str = "100644") -> None:
        self.content = b'{"name":"bounded-fixture"}\n'
        digest = hashlib.sha1(
            b"blob " + str(len(self.content)).encode() + b"\0" + self.content
        ).hexdigest()
        self.entry = RepositorySnapshotEntry(
            path="package.json",
            mode=mode,
            object_type="blob",
            sha="b" * 40 if bad_digest else digest,
            size_bytes=len(self.content),
        )
        self.blob_reads = 0

    async def read_tree(self, base_sha: str) -> RepositorySnapshotTree:
        assert base_sha == "a" * 40
        return RepositorySnapshotTree(
            requested_base_sha=base_sha,
            tree_sha="c" * 40,
            provider_truncated=False,
            provider_reads=2,
            entries=[self.entry],
        )

    async def read_blob(self, entry: RepositorySnapshotEntry) -> bytes:
        assert entry is self.entry
        self.blob_reads += 1
        return self.content


@pytest.mark.anyio
async def test_source_transfer_is_exact_sha_deterministic_and_does_not_execute() -> None:
    fixture = SnapshotFixture()
    archive = await _build_source_archive(cast(GitHubRepositorySnapshotSource, fixture), "a" * 40)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as opened:
        member = opened.getmember("package.json")
        content = opened.extractfile(member)
        assert content is not None and content.read() == fixture.content
        assert member.mtime == 0


@pytest.mark.anyio
async def test_source_transfer_rejects_blob_integrity_mismatch() -> None:
    fixture = SnapshotFixture(bad_digest=True)
    with pytest.raises(ValueError, match="digest mismatch"):
        await _build_source_archive(cast(GitHubRepositorySnapshotSource, fixture), "a" * 40)


@pytest.mark.anyio
async def test_source_transfer_rejects_links_before_blob_read() -> None:
    fixture = SnapshotFixture(mode="120000")
    with pytest.raises(ValueError, match="links"):
        await _build_source_archive(cast(GitHubRepositorySnapshotSource, fixture), "a" * 40)
    assert fixture.blob_reads == 0
