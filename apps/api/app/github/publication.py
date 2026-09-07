"""Only the approved run publication protocol; no browser-controlled Git primitives."""

import json
from collections.abc import Awaitable, Callable
from datetime import UTC
from typing import Any
from urllib.parse import quote

import httpx2 as httpx
from pydantic import BaseModel, TypeAdapter

from app.github.client import GitHubClient
from app.github.service import AuthorizedRepository
from app.models import Approval
from app.models.pull_request import PullRequestRecord
from app.publication.contracts import PublicationFailure, PullRequest, Reference
from app.review.build import blob_sha
from app.review.contracts import ReviewArtifact


class PublicationAdapter:
    def __init__(
        self,
        client: GitHubClient,
        authorization: AuthorizedRepository,
        before_write: Callable[[], Awaitable[None]] | None = None,
    ) -> None:
        self.client, self.authorization = client, authorization
        self.before_write = before_write
        repo = authorization.repository
        self.path = client._repository_path(repo.owner, repo.name)

    async def request(
        self,
        method: str,
        suffix: str,
        body: dict[str, Any] | None = None,
        params: dict[str, str | int] | None = None,
    ) -> Any:
        settings = self.client._settings
        if method != "GET":
            if self.before_write is None:
                raise PublicationFailure("PUBLICATION_WRITE_FENCE_REQUIRED")
            await self.before_write()
        try:
            async with self.client._client.stream(
                method,
                str(settings.github_api_base_url).rstrip("/") + self.path + suffix,
                headers={
                    "Authorization": "Bearer " + self.authorization.access_token,
                    "Accept": "application/vnd.github+json",
                    "X-GitHub-Api-Version": settings.github_api_version,
                    "User-Agent": "issue-to-pr-agent",
                },
                json=body,
                params=params,
            ) as response:
                data = bytearray()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > 8388608:
                        raise PublicationFailure("GITHUB_RESPONSE_TOO_LARGE")
                code = response.status_code
                if code == 404 and method == "GET":
                    return None
                if code == 401:
                    raise PublicationFailure("GITHUB_CREDENTIAL_INVALID")
                if code in {403, 429}:
                    limited = (
                        code == 429
                        or response.headers.get("X-RateLimit-Remaining") == "0"
                        or "Retry-After" in response.headers
                    )
                    raise PublicationFailure(
                        "GITHUB_RATE_LIMITED" if limited else "GITHUB_WRITE_FORBIDDEN",
                        retryable=limited,
                    )
                if code >= 500:
                    raise PublicationFailure(
                        "GITHUB_WRITE_AMBIGUOUS" if method != "GET" else "GITHUB_UNAVAILABLE",
                        retryable=True,
                    )
                if code in {409, 422}:
                    raise PublicationFailure("GITHUB_REF_OR_PR_CONFLICT")
                if code >= 400 or 300 <= code < 400:
                    raise PublicationFailure("GITHUB_PUBLICATION_POLICY")
                return json.loads(data)
        except (httpx.TimeoutException, httpx.HTTPError):
            raise PublicationFailure(
                "GITHUB_WRITE_AMBIGUOUS" if method != "GET" else "GITHUB_UNAVAILABLE",
                retryable=True,
            ) from None
        except (ValueError, UnicodeError):
            raise PublicationFailure("GITHUB_RESPONSE_INVALID") from None

    async def parsed[T: BaseModel](
        self, schema: type[T], method: str, suffix: str, body: dict[str, Any] | None = None
    ) -> T:
        try:
            return schema.model_validate(await self.request(method, suffix, body))
        except ValueError:
            raise PublicationFailure("GITHUB_RESPONSE_INVALID") from None

    async def ref(self, name: str) -> Reference | None:
        value = await self.request("GET", "/git/ref/heads/" + quote(name, safe=""))
        if value is None:
            return None
        try:
            result = Reference.model_validate(value)
        except ValueError:
            raise PublicationFailure("GITHUB_RESPONSE_INVALID") from None
        if result.ref != "refs/heads/" + name:
            raise PublicationFailure("GITHUB_REF_CONFLICT")
        return result

    async def base(self, record: PullRequestRecord) -> str:
        ref = await self.ref(self.authorization.repository.default_branch)
        if ref is None:
            raise PublicationFailure("GITHUB_REPOSITORY_UNAVAILABLE")
        return ref.object.sha

    async def tree_payload(self, artifact: ReviewArtifact) -> dict[str, Any]:
        commit = await self.client.get_commit(
            self.authorization.access_token,
            owner=self.authorization.repository.owner,
            repository=self.authorization.repository.name,
            ref=artifact.base_sha,
        )
        if commit.sha.lower() != artifact.base_sha or commit.commit is None:
            raise PublicationFailure("PUBLICATION_ARTIFACT_INVALID")
        base_tree = commit.commit.tree.sha
        tree = await self.client.get_tree(
            self.authorization.access_token,
            owner=self.authorization.repository.owner,
            repository=self.authorization.repository.name,
            tree_sha=base_tree,
        )
        if tree.truncated or len(tree.tree) > 20000:
            raise PublicationFailure("PUBLICATION_TREE_UNSUPPORTED")
        entries = {entry.path: entry for entry in tree.tree}
        changes: list[dict[str, Any]] = []
        for file in artifact.files:
            if file.path.casefold().startswith(".github/workflows/"):
                raise PublicationFailure("PUBLICATION_WORKFLOW_WRITE_FORBIDDEN")
            old = entries.get(file.path)
            if file.before is None:
                if old is not None:
                    raise PublicationFailure("PUBLICATION_ARTIFACT_INVALID")
            elif (
                old is None
                or old.type != "blob"
                or old.mode != file.mode
                or old.sha != blob_sha(file.before.encode())
            ):
                raise PublicationFailure("PUBLICATION_ARTIFACT_INVALID")
            item: dict[str, Any] = {"path": file.path, "mode": file.mode, "type": "blob"}
            if file.after is None:
                item["sha"] = None
            else:
                item["content"] = file.after
            changes.append(item)
        return {"base_tree": base_tree, "tree": changes}

    async def validate_tree(self, artifact: ReviewArtifact, tree_sha: str, base_tree: str) -> None:
        repo = self.authorization.repository
        original = await self.client.get_tree(
            self.authorization.access_token,
            owner=repo.owner,
            repository=repo.name,
            tree_sha=base_tree,
        )
        final = await self.client.get_tree(
            self.authorization.access_token,
            owner=repo.owner,
            repository=repo.name,
            tree_sha=tree_sha,
        )
        if original.truncated or final.truncated or len(final.tree) > 20030:
            raise PublicationFailure("PUBLICATION_TREE_UNSUPPORTED")
        expected = {e.path: (e.mode, e.type, e.sha) for e in original.tree if e.type != "tree"}
        for file in artifact.files:
            if file.after is None:
                expected.pop(file.path, None)
            else:
                expected[file.path] = (file.mode, "blob", blob_sha(file.after.encode()))
        actual = {e.path: (e.mode, e.type, e.sha) for e in final.tree if e.type != "tree"}
        if actual != expected:
            raise PublicationFailure("PUBLICATION_TREE_MISMATCH")

    async def validate_commit(self, record: PullRequestRecord, approval: Approval) -> None:
        value = await self.request("GET", "/git/commits/" + str(record.commit_sha))
        payload = self.commit_payload(record, approval)
        if (
            not isinstance(value, dict)
            or value.get("sha") != record.commit_sha
            or value.get("tree", {}).get("sha") != record.tree_sha
            or [p.get("sha") for p in value.get("parents", [])] != [record.base_sha]
            or value.get("message", "").rstrip("\n") != payload["message"]
        ):
            raise PublicationFailure("PUBLICATION_COMMIT_MISMATCH")

    @staticmethod
    def commit_payload(record: PullRequestRecord, approval: Approval) -> dict[str, Any]:
        stamp = approval.created_at.astimezone(UTC).replace(microsecond=0).isoformat()
        author = {
            "name": "Issue to PR Agent",
            "email": "issue-to-pr@users.noreply.github.com",
            "date": stamp,
        }
        return {
            "message": (
                f"Approved implementation for run {record.run_id}\n\n"
                f"Artifact: {record.artifact_digest}"
            ),
            "tree": record.tree_sha,
            "parents": [record.base_sha],
            "author": author,
            "committer": author,
        }

    @staticmethod
    def marker(record: PullRequestRecord) -> str:
        return f"<!-- issue-to-pr:{record.run_id}:{record.artifact_digest} -->"

    async def find_pr(self, record: PullRequestRecord) -> PullRequest | None:
        values = await self.request(
            "GET",
            "/pulls",
            params={
                "state": "all",
                "head": self.authorization.repository.owner + ":" + record.head_branch,
                "base": record.base_branch,
                "per_page": 100,
            },
        )
        try:
            items = TypeAdapter(list[PullRequest]).validate_python(values)
        except ValueError:
            raise PublicationFailure("GITHUB_RESPONSE_INVALID") from None
        if len(items) >= 100 or len(items) > 1:
            raise PublicationFailure("GITHUB_PR_CONFLICT")
        if not items:
            return None
        self.validate_pr(record, items[0])
        return items[0]

    def validate_pr(self, record: PullRequestRecord, pr: PullRequest) -> None:
        repo = self.authorization.repository
        if (
            pr.head.ref != record.head_branch
            or pr.base.ref != record.base_branch
            or pr.head.sha != record.commit_sha
            or pr.head.repo.id != repo.github_repository_id
            or pr.base.repo.id != repo.github_repository_id
            or self.marker(record) not in (pr.body or "")
            or pr.html_url != f"https://github.com/{repo.owner}/{repo.name}/pull/{pr.number}"
        ):
            raise PublicationFailure("GITHUB_PR_CONFLICT")
