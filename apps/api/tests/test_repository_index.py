import hashlib
from pathlib import Path
from typing import cast
from uuid import UUID

import pytest
from pydantic import ValidationError

from app.github.client import GitHubClient
from app.github.schemas import (
    GitHubBlob,
    GitHubCommit,
    GitHubCommitDetails,
    GitHubCommitTreePointer,
    GitHubTree,
    GitHubTreeEntry,
)
from app.repository_intelligence import (
    FileClassification,
    PreparedRepositoryTarget,
    RepositoryIndexer,
    RepositoryIndexLimits,
    RepositorySnapshotEntry,
    RepositorySnapshotTree,
)
from app.repository_intelligence.contracts import RepositorySnapshotReadError
from app.repository_intelligence.github_source import GitHubRepositorySnapshotSource

FIXTURE_ROOT = (
    Path(__file__).resolve().parents[3] / "tests" / "fixtures" / "repos" / "repository-index-node"
)
BASE_SHA = "a" * 40
TREE_SHA = "b" * 40


class FixtureSnapshotSource:
    def __init__(
        self,
        content: dict[str, bytes],
        *,
        entries: list[RepositorySnapshotEntry] | None = None,
        requested_base_sha: str = BASE_SHA,
        provider_truncated: bool = False,
    ) -> None:
        self.content = content
        self.requested_base_sha = requested_base_sha
        self.provider_truncated = provider_truncated
        self.tree_requests: list[str] = []
        self.blob_reads: list[str] = []
        self.entries = entries or [self._entry(path, value) for path, value in content.items()]

    @staticmethod
    def _entry(path: str, content: bytes) -> RepositorySnapshotEntry:
        return RepositorySnapshotEntry(
            path=path,
            mode="100644",
            object_type="blob",
            sha=hashlib.sha1(content).hexdigest(),
            size_bytes=len(content),
        )

    async def read_tree(self, base_sha: str) -> RepositorySnapshotTree:
        self.tree_requests.append(base_sha)
        return RepositorySnapshotTree(
            requested_base_sha=self.requested_base_sha,
            tree_sha=TREE_SHA,
            entries=self.entries,
            provider_truncated=self.provider_truncated,
        )

    async def read_blob(self, entry: RepositorySnapshotEntry) -> bytes:
        self.blob_reads.append(entry.path)
        return self.content[entry.path]


class FakeGitHubSnapshotClient:
    def __init__(self) -> None:
        self.commit_ref: str | None = None
        self.tree_ref: str | None = None
        self.returned_tree_sha = "c" * 40
        self.content = b"export const exactBase = true;"

    async def get_commit(self, _: str, **kwargs: str) -> GitHubCommit:
        self.commit_ref = kwargs["ref"]
        return GitHubCommit(
            sha=BASE_SHA,
            commit=GitHubCommitDetails(tree=GitHubCommitTreePointer(sha="c" * 40)),
        )

    async def get_tree(self, _: str, **kwargs: str) -> GitHubTree:
        self.tree_ref = kwargs["tree_sha"]
        return GitHubTree(
            sha=self.returned_tree_sha,
            truncated=False,
            tree=[
                GitHubTreeEntry(
                    path="src/exact.ts",
                    mode="100644",
                    type="blob",
                    sha="d" * 40,
                    size=len(self.content),
                )
            ],
        )

    async def get_blob(self, _: str, **kwargs: str) -> GitHubBlob:
        assert kwargs["blob_sha"] == "d" * 40
        import base64

        return GitHubBlob(
            content=base64.b64encode(self.content).decode("ascii"),
            encoding="base64",
            sha="d" * 40,
            size=len(self.content),
        )


def fixture_content() -> dict[str, bytes]:
    return {
        (
            ".gitignore"
            if path.relative_to(FIXTURE_ROOT).as_posix() == ".gitignore.fixture"
            else path.relative_to(FIXTURE_ROOT).as_posix()
        ): path.read_bytes()
        for path in FIXTURE_ROOT.rglob("*")
        if path.is_file()
    }


def target() -> PreparedRepositoryTarget:
    return PreparedRepositoryTarget(
        preparation_id=UUID("10000000-0000-4000-8000-000000000001"),
        repository_id=UUID("20000000-0000-4000-8000-000000000002"),
        owner="fixture-owner",
        repository="fixture-repository",
        base_sha=BASE_SHA,
    )


@pytest.mark.anyio
async def test_small_repository_is_indexed_against_the_prepared_sha() -> None:
    source = FixtureSnapshotSource(fixture_content())
    result = await RepositoryIndexer().index(target(), source)

    assert source.tree_requests == [BASE_SHA]
    assert result.base_sha == BASE_SHA
    assert result.tree_sha == TREE_SHA
    assert result.status == "COMPLETE"
    assert result.statistics.files_indexed == len(result.files)
    assert result.statistics.duration_ms >= 0


@pytest.mark.anyio
async def test_github_source_resolves_the_tree_from_the_exact_prepared_commit() -> None:
    fake = FakeGitHubSnapshotClient()
    source = GitHubRepositorySnapshotSource(cast(GitHubClient, fake), "controlled-token", target())
    result = await RepositoryIndexer().index(target(), source)

    assert fake.commit_ref == BASE_SHA
    assert fake.tree_ref == "c" * 40
    assert result.base_sha == BASE_SHA
    assert result.files[0].path == "src/exact.ts"
    assert result.statistics.provider_reads == 3


@pytest.mark.anyio
async def test_github_source_rejects_a_tree_that_does_not_match_the_prepared_commit() -> None:
    fake = FakeGitHubSnapshotClient()
    fake.returned_tree_sha = "e" * 40
    source = GitHubRepositorySnapshotSource(cast(GitHubClient, fake), "controlled-token", target())

    with pytest.raises(RepositorySnapshotReadError, match="TREE_SHA_MISMATCH"):
        await source.read_tree(BASE_SHA)


@pytest.mark.anyio
async def test_gitignore_rules_and_negation_are_applied() -> None:
    result = await RepositoryIndexer().index(target(), FixtureSnapshotSource(fixture_content()))
    paths = {item.path for item in result.files}

    assert "ignored/secret.ts" not in paths
    assert "generated/client.ts" not in paths
    assert "debug.log" not in paths
    assert "keep.log" in paths
    assert result.statistics.gitignored_files == 3


@pytest.mark.anyio
async def test_dependency_build_coverage_and_generated_noise_is_excluded() -> None:
    result = await RepositoryIndexer().index(target(), FixtureSnapshotSource(fixture_content()))
    paths = {item.path for item in result.files}

    assert "node_modules/dependency/index.js" not in paths
    assert "dist/bundle.js" not in paths
    assert "coverage/lcov.info" not in paths
    assert result.statistics.noise_files_excluded == 3


@pytest.mark.anyio
async def test_binary_and_unsupported_tree_entries_are_skipped() -> None:
    content = fixture_content() | {
        "assets/logo.png": b"not-fetched-known-binary",
        "data/raw.dat": b"prefix\x00suffix",
        "linked.ts": b"src/index.ts",
    }
    entries = [FixtureSnapshotSource._entry(path, value) for path, value in content.items()]
    entries[-1] = RepositorySnapshotEntry(
        path="linked.ts",
        mode="120000",
        object_type="blob",
        sha=entries[-1].sha,
        size_bytes=entries[-1].size_bytes,
    )
    entries.append(
        RepositorySnapshotEntry(
            path="submodule",
            mode="160000",
            object_type="commit",
            sha="c" * 40,
        )
    )
    result = await RepositoryIndexer().index(
        target(), FixtureSnapshotSource(content, entries=entries)
    )
    paths = {item.path for item in result.files}

    assert "assets/logo.png" not in paths
    assert "data/raw.dat" not in paths
    assert "linked.ts" not in paths
    assert result.statistics.binary_files_skipped == 2
    assert result.statistics.unsupported_entries_skipped == 2


@pytest.mark.anyio
async def test_language_detection_is_extension_evidence_based() -> None:
    result = await RepositoryIndexer().index(target(), FixtureSnapshotSource(fixture_content()))
    languages = {item.language: item.file_count for item in result.structure.languages}

    assert languages["TypeScript"] >= 5
    assert languages["JSON"] >= 4
    assert all(item.language is None for item in result.files if item.path == "keep.log")


@pytest.mark.anyio
async def test_manifests_configs_and_frameworks_require_exact_evidence() -> None:
    result = await RepositoryIndexer().index(target(), FixtureSnapshotSource(fixture_content()))
    frameworks = {item.framework: item.evidence_paths for item in result.structure.frameworks}

    assert "package.json" in result.structure.manifest_paths
    assert "pnpm-lock.yaml" in result.structure.manifest_paths
    assert "tsconfig.json" in result.structure.config_paths
    assert frameworks["Next.js"] == ["apps/web/package.json"]
    assert frameworks["React"] == ["apps/web/package.json", "package.json"]
    assert frameworks["Vite"] == ["package.json"]


@pytest.mark.anyio
async def test_test_files_and_directories_are_identified() -> None:
    result = await RepositoryIndexer().index(target(), FixtureSnapshotSource(fixture_content()))
    test_file = next(item for item in result.files if item.path == "tests/index.test.ts")

    assert test_file.classification is FileClassification.TEST
    assert "tests" in result.structure.test_directories


@pytest.mark.anyio
async def test_lightweight_symbols_imports_and_relative_references_are_bounded() -> None:
    result = await RepositoryIndexer().index(target(), FixtureSnapshotSource(fixture_content()))
    entry = next(item for item in result.files if item.path == "src/index.ts")

    assert entry.symbols == ["greet", "viewLibrary"]
    assert entry.imports == ["./lib/greeting", "react"]
    assert entry.references == ["./lib/greeting"]


@pytest.mark.anyio
async def test_monorepo_like_structure_is_detected_without_claiming_universal_support() -> None:
    result = await RepositoryIndexer().index(target(), FixtureSnapshotSource(fixture_content()))

    assert result.structure.workspace_like is True
    assert result.structure.package_roots == ["", "apps/web", "packages/shared"]
    assert "package.json" in result.structure.workspace_evidence
    web_file = next(item for item in result.files if item.path == "apps/web/src/page.tsx")
    assert web_file.package_root == "apps/web"


@pytest.mark.anyio
async def test_configured_limits_produce_visible_partial_index_metadata() -> None:
    limits = RepositoryIndexLimits(
        max_tree_entries=100,
        max_indexed_files=3,
        max_file_bytes=10_000,
        max_total_bytes=100_000,
        max_provider_reads=20,
        max_signals_per_file=10,
    )
    result = await RepositoryIndexer(limits).index(
        target(), FixtureSnapshotSource(fixture_content(), provider_truncated=True)
    )

    assert result.status == "PARTIAL"
    assert result.limits == limits
    assert result.statistics.files_indexed == 3
    assert result.statistics.limit_reasons == [
        "INDEXED_FILE_LIMIT",
        "PROVIDER_TREE_TRUNCATED",
    ]


@pytest.mark.anyio
async def test_oversized_file_limit_is_visible_and_marks_the_index_partial() -> None:
    content = {
        "src/small.ts": b"export const small = true;",
        "src/oversized.ts": b"x" * 1_025,
    }
    limits = RepositoryIndexLimits(max_file_bytes=1_024)
    result = await RepositoryIndexer(limits).index(target(), FixtureSnapshotSource(content))

    assert result.status == "PARTIAL"
    assert result.statistics.oversized_files_skipped == 1
    assert result.statistics.limit_reasons == ["FILE_SIZE_LIMIT"]
    assert {item.path for item in result.files} == {"src/small.ts"}


@pytest.mark.anyio
async def test_signal_limit_is_visible_per_file_and_marks_the_index_partial() -> None:
    content = {"src/signals.ts": b"export const alpha = 1; export const beta = 2;"}
    limits = RepositoryIndexLimits(max_signals_per_file=1)
    result = await RepositoryIndexer(limits).index(target(), FixtureSnapshotSource(content))

    assert result.status == "PARTIAL"
    assert result.files[0].signals_truncated is True
    assert result.statistics.signal_limited_files == 1
    assert result.statistics.limit_reasons == ["SIGNAL_LIMIT"]


@pytest.mark.anyio
async def test_repeat_indexing_same_repository_and_sha_has_same_semantic_digest() -> None:
    content = fixture_content()
    first = await RepositoryIndexer().index(target(), FixtureSnapshotSource(content))
    second = await RepositoryIndexer().index(target(), FixtureSnapshotSource(content))

    assert first.content_digest == second.content_digest
    assert first.files == second.files
    assert first.structure == second.structure
    assert first.statistics.model_dump(exclude={"duration_ms"}) == second.statistics.model_dump(
        exclude={"duration_ms"}
    )


@pytest.mark.anyio
async def test_malformed_content_degrades_safely_without_stopping_the_index() -> None:
    content = fixture_content() | {
        "packages/broken/package.json": b"{not valid JSON",
        "unsupported/invalid.txt": b"\xff\xfe\x00",
    }
    result = await RepositoryIndexer().index(target(), FixtureSnapshotSource(content))
    paths = {item.path for item in result.files}

    assert "malformed/unusual.ts" in paths
    assert "packages/broken/package.json" in paths
    assert "unsupported/invalid.txt" not in paths
    assert result.statistics.parser_failures == 1
    assert result.statistics.binary_files_skipped == 1


def test_untrusted_tree_paths_are_rejected_before_indexing() -> None:
    with pytest.raises(ValidationError):
        RepositorySnapshotEntry(
            path="../escape.ts",
            mode="100644",
            object_type="blob",
            sha="d" * 40,
            size_bytes=1,
        )


@pytest.mark.anyio
async def test_snapshot_source_cannot_substitute_another_base_sha() -> None:
    with pytest.raises(ValueError, match="prepared base SHA"):
        await RepositoryIndexer().index(
            target(),
            FixtureSnapshotSource(fixture_content(), requested_base_sha="f" * 40),
        )
