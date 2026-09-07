from __future__ import annotations

import base64
import binascii

from app.github.client import GitHubClient, GitHubClientError, GitHubFailure
from app.repository_intelligence.contracts import (
    PreparedRepositoryTarget,
    RepositorySnapshotEntry,
    RepositorySnapshotReadError,
    RepositorySnapshotTree,
)


class GitHubRepositorySnapshotSource:
    """Read one prepared immutable GitHub tree through the existing typed client."""

    def __init__(
        self,
        client: GitHubClient,
        access_token: str,
        target: PreparedRepositoryTarget,
    ) -> None:
        self._client = client
        self._access_token = access_token
        self._target = target

    async def read_tree(self, base_sha: str) -> RepositorySnapshotTree:
        if base_sha != self._target.base_sha:
            raise ValueError("repository tree request must use the prepared base SHA")
        try:
            commit = await self._client.get_commit(
                self._access_token,
                owner=self._target.owner,
                repository=self._target.repository,
                ref=base_sha,
            )
            if commit.sha.casefold() != base_sha.casefold() or commit.commit is None:
                raise RepositorySnapshotReadError("COMMIT_TREE_INVALID", fatal=True)
            tree = await self._client.get_tree(
                self._access_token,
                owner=self._target.owner,
                repository=self._target.repository,
                tree_sha=commit.commit.tree.sha,
            )
            if tree.sha.casefold() != commit.commit.tree.sha.casefold():
                raise RepositorySnapshotReadError("TREE_SHA_MISMATCH", fatal=True)
        except RepositorySnapshotReadError:
            raise
        except GitHubClientError as exc:
            raise RepositorySnapshotReadError(exc.failure.value, fatal=True) from exc
        return RepositorySnapshotTree(
            requested_base_sha=base_sha,
            tree_sha=tree.sha.lower(),
            provider_truncated=tree.truncated,
            provider_reads=2,
            entries=[
                RepositorySnapshotEntry(
                    path=entry.path,
                    mode=entry.mode,
                    object_type=entry.type,
                    sha=entry.sha.lower(),
                    size_bytes=entry.size,
                )
                for entry in tree.tree
            ],
        )

    async def read_blob(self, entry: RepositorySnapshotEntry) -> bytes:
        try:
            blob = await self._client.get_blob(
                self._access_token,
                owner=self._target.owner,
                repository=self._target.repository,
                blob_sha=entry.sha,
            )
        except GitHubClientError as exc:
            fatal = exc.failure not in {
                GitHubFailure.RESOURCE_NOT_FOUND,
                GitHubFailure.RESPONSE_INVALID,
            }
            raise RepositorySnapshotReadError(exc.failure.value, fatal=fatal) from exc
        if blob.sha.casefold() != entry.sha.casefold():
            raise RepositorySnapshotReadError("BLOB_SHA_MISMATCH", fatal=False)
        try:
            compact = "".join(blob.content.split())
            content = base64.b64decode(compact.encode("ascii"), validate=True)
        except (UnicodeEncodeError, binascii.Error) as exc:
            raise RepositorySnapshotReadError("BLOB_CONTENT_INVALID", fatal=False) from exc
        if len(content) != blob.size:
            raise RepositorySnapshotReadError("BLOB_SIZE_MISMATCH", fatal=False)
        if entry.size_bytes is not None and len(content) != entry.size_bytes:
            raise RepositorySnapshotReadError("BLOB_SIZE_MISMATCH", fatal=False)
        return content
