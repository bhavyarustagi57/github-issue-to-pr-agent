from __future__ import annotations

import hashlib
import json
import re
import time
from collections import defaultdict
from pathlib import PurePosixPath
from typing import Any

from app.repository_intelligence.contracts import (
    FileClassification,
    FileMetadata,
    FrameworkEvidence,
    LanguageSummary,
    PreparedRepositoryTarget,
    RepositoryIndex,
    RepositoryIndexLimits,
    RepositoryIndexStatistics,
    RepositoryIndexStatus,
    RepositorySnapshotEntry,
    RepositorySnapshotReadError,
    RepositorySnapshotSource,
    RepositoryStructure,
)
from app.repository_intelligence.ignore import (
    has_known_binary_extension,
    is_gitignored,
    is_noise_path,
    looks_binary,
    parse_gitignore,
)

LANGUAGES = {
    ".cjs": "JavaScript",
    ".css": "CSS",
    ".html": "HTML",
    ".js": "JavaScript",
    ".jsx": "JavaScript",
    ".json": "JSON",
    ".mjs": "JavaScript",
    ".md": "Markdown",
    ".mdx": "Markdown",
    ".mts": "TypeScript",
    ".scss": "SCSS",
    ".sh": "Shell",
    ".toml": "TOML",
    ".ts": "TypeScript",
    ".tsx": "TypeScript",
    ".yaml": "YAML",
    ".yml": "YAML",
}

MANIFEST_NAMES = frozenset(
    {
        "package.json",
        "package-lock.json",
        "pnpm-lock.yaml",
        "pnpm-workspace.yaml",
        "npm-shrinkwrap.json",
    }
)

CONFIG_NAMES = frozenset(
    {
        ".editorconfig",
        ".eslintignore",
        ".eslintrc",
        ".gitignore",
        ".npmrc",
        ".prettierignore",
        ".prettierrc",
        "biome.json",
        "eslint.config.js",
        "eslint.config.mjs",
        "jest.config.js",
        "next.config.js",
        "next.config.mjs",
        "next.config.ts",
        "tsconfig.json",
        "vite.config.js",
        "vite.config.ts",
        "vitest.config.js",
        "vitest.config.ts",
    }
)

FRAMEWORK_PACKAGES = {
    "@angular/core": "Angular",
    "@nestjs/core": "NestJS",
    "express": "Express",
    "fastify": "Fastify",
    "next": "Next.js",
    "react": "React",
    "svelte": "Svelte",
    "vite": "Vite",
    "vue": "Vue",
}

SYMBOL_PATTERNS = (
    re.compile(r"\b(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)"),
    re.compile(
        r"\b(?:export\s+)?(?:default\s+)?(?:class|interface|type|enum)\s+([A-Za-z_$][\w$]*)"
    ),
    re.compile(r"\b(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)"),
)

IMPORT_PATTERNS = (
    re.compile(r"\bimport\s+(?:[^;]*?\s+from\s+)?[\"']([^\"']+)[\"']"),
    re.compile(r"\brequire\(\s*[\"']([^\"']+)[\"']\s*\)"),
    re.compile(r"\bimport\(\s*[\"']([^\"']+)[\"']\s*\)"),
)


class RepositoryIndexer:
    """Build a bounded deterministic map without executing or modeling repository content."""

    def __init__(self, limits: RepositoryIndexLimits | None = None) -> None:
        self.limits = limits or RepositoryIndexLimits()

    async def index(
        self,
        target: PreparedRepositoryTarget,
        source: RepositorySnapshotSource,
    ) -> RepositoryIndex:
        started = time.perf_counter()
        tree = await source.read_tree(target.base_sha)
        if tree.requested_base_sha != target.base_sha:
            raise ValueError("snapshot source did not use the prepared base SHA")

        discovered = sorted(tree.entries, key=lambda item: item.path)
        limit_reasons: set[str] = set()
        if tree.provider_truncated:
            limit_reasons.add("PROVIDER_TREE_TRUNCATED")
        if len(discovered) > self.limits.max_tree_entries:
            discovered = discovered[: self.limits.max_tree_entries]
            limit_reasons.add("TREE_ENTRY_LIMIT")

        unsupported_entries = sum(
            entry.object_type == "commit"
            or (entry.object_type == "blob" and entry.mode == "120000")
            for entry in discovered
        )
        candidates = [
            entry for entry in discovered if entry.object_type == "blob" and entry.mode != "120000"
        ]
        provider_reads = tree.provider_reads
        unreadable_files = 0
        oversized_files = 0
        parser_failures = 0
        cached_content: dict[str, tuple[bytes, str | None]] = {}
        pre_skipped_oversized: set[str] = set()
        ignore_rules = []

        gitignore_entries = sorted(
            (
                entry
                for entry in candidates
                if PurePosixPath(entry.path).name == ".gitignore" and not is_noise_path(entry.path)
            ),
            key=lambda entry: (len(PurePosixPath(entry.path).parts), entry.path),
        )
        for entry in gitignore_entries:
            if entry.size_bytes is not None and entry.size_bytes > self.limits.max_file_bytes:
                oversized_files += 1
                pre_skipped_oversized.add(entry.path)
                limit_reasons.add("FILE_SIZE_LIMIT")
                continue
            if provider_reads >= self.limits.max_provider_reads:
                limit_reasons.add("PROVIDER_READ_LIMIT")
                break
            try:
                provider_reads += 1
                raw = await source.read_blob(entry)
            except RepositorySnapshotReadError as exc:
                if exc.fatal:
                    raise
                unreadable_files += 1
                continue
            if len(raw) > self.limits.max_file_bytes:
                oversized_files += 1
                pre_skipped_oversized.add(entry.path)
                limit_reasons.add("FILE_SIZE_LIMIT")
                continue
            text = _decode_text(raw)
            cached_content[entry.path] = (raw, text)
            if text is None:
                continue
            ignore_rules.extend(
                parse_gitignore(
                    text,
                    base_directory=_directory(entry.path),
                )
            )

        files: list[FileMetadata] = []
        decoded_files: dict[str, str] = {}
        gitignored_files = 0
        noise_files = 0
        binary_files = 0
        signal_limited_files = 0
        bytes_indexed = 0
        sorted_candidates = sorted(candidates, key=_entry_priority)
        package_roots = _package_roots(
            [
                entry
                for entry in candidates
                if not is_noise_path(entry.path)
                and not is_gitignored(entry.path, ignore_rules)
                and (entry.size_bytes is None or entry.size_bytes <= self.limits.max_file_bytes)
            ]
        )

        for entry in sorted_candidates:
            if entry.path in pre_skipped_oversized:
                continue
            if is_noise_path(entry.path):
                noise_files += 1
                continue
            if is_gitignored(entry.path, ignore_rules):
                gitignored_files += 1
                continue
            if has_known_binary_extension(entry.path):
                binary_files += 1
                continue
            if entry.size_bytes is not None and entry.size_bytes > self.limits.max_file_bytes:
                oversized_files += 1
                limit_reasons.add("FILE_SIZE_LIMIT")
                continue
            if len(files) >= self.limits.max_indexed_files:
                limit_reasons.add("INDEXED_FILE_LIMIT")
                continue
            if (
                entry.size_bytes is not None
                and bytes_indexed + entry.size_bytes > self.limits.max_total_bytes
            ):
                limit_reasons.add("TOTAL_BYTE_LIMIT")
                continue

            cached = cached_content.get(entry.path)
            if cached is None:
                if provider_reads >= self.limits.max_provider_reads:
                    limit_reasons.add("PROVIDER_READ_LIMIT")
                    continue
                try:
                    provider_reads += 1
                    raw = await source.read_blob(entry)
                except RepositorySnapshotReadError as exc:
                    if exc.fatal:
                        raise
                    unreadable_files += 1
                    continue
                text = _decode_text(raw)
            else:
                raw, text = cached

            if len(raw) > self.limits.max_file_bytes:
                oversized_files += 1
                limit_reasons.add("FILE_SIZE_LIMIT")
                continue
            if bytes_indexed + len(raw) > self.limits.max_total_bytes:
                limit_reasons.add("TOTAL_BYTE_LIMIT")
                continue
            if text is None or looks_binary(raw):
                binary_files += 1
                continue

            metadata = _metadata_for(
                entry,
                raw,
                text,
                package_roots=package_roots,
                max_signals=self.limits.max_signals_per_file,
            )
            files.append(metadata)
            if metadata.signals_truncated:
                signal_limited_files += 1
                limit_reasons.add("SIGNAL_LIMIT")
            decoded_files[entry.path] = text
            bytes_indexed += len(raw)

        structure, structure_parser_failures = _build_structure(files, decoded_files)
        parser_failures += structure_parser_failures
        statistics_without_duration = RepositoryIndexStatistics(
            tree_entries_discovered=len(tree.entries),
            tree_entries_considered=len(discovered),
            candidate_files_discovered=len(candidates),
            files_indexed=len(files),
            bytes_indexed=bytes_indexed,
            gitignored_files=gitignored_files,
            noise_files_excluded=noise_files,
            binary_files_skipped=binary_files,
            oversized_files_skipped=oversized_files,
            unsupported_entries_skipped=unsupported_entries,
            unreadable_files_skipped=unreadable_files,
            parser_failures=parser_failures,
            signal_limited_files=signal_limited_files,
            provider_reads=provider_reads,
            limit_reasons=sorted(limit_reasons),
            duration_ms=0,
        )
        content_digest = _content_digest(
            target=target,
            tree_sha=tree.tree_sha,
            limits=self.limits,
            files=files,
            structure=structure,
            statistics=statistics_without_duration.model_dump(exclude={"duration_ms"}),
        )
        statistics = statistics_without_duration.model_copy(
            update={"duration_ms": max(0, int((time.perf_counter() - started) * 1_000))}
        )
        return RepositoryIndex(
            limits=self.limits,
            preparation_id=target.preparation_id,
            repository_id=target.repository_id,
            base_sha=target.base_sha,
            tree_sha=tree.tree_sha,
            status=(
                RepositoryIndexStatus.PARTIAL
                if limit_reasons or unreadable_files or parser_failures
                else RepositoryIndexStatus.COMPLETE
            ),
            files=files,
            structure=structure,
            statistics=statistics,
            content_digest=content_digest,
        )


def _entry_priority(entry: RepositorySnapshotEntry) -> tuple[int, str]:
    classification = _classification(entry.path)
    priority = {
        FileClassification.MANIFEST: 0,
        FileClassification.CONFIG: 1,
        FileClassification.SOURCE: 2,
        FileClassification.TEST: 2,
        FileClassification.DOCUMENTATION: 3,
        FileClassification.OTHER: 4,
    }[classification]
    return priority, entry.path


def _decode_text(content: bytes) -> str | None:
    if looks_binary(content):
        return None
    try:
        return content.decode("utf-8-sig")
    except UnicodeDecodeError:
        return None


def _language(path: str) -> str | None:
    return LANGUAGES.get(PurePosixPath(path).suffix.casefold())


def _classification(path: str) -> FileClassification:
    pure = PurePosixPath(path)
    filename = pure.name.casefold()
    parts = [part.casefold() for part in pure.parts]
    if filename in MANIFEST_NAMES:
        return FileClassification.MANIFEST
    if _is_test_path(path):
        return FileClassification.TEST
    if filename in CONFIG_NAMES or filename.startswith((".eslintrc.", ".prettierrc.")):
        return FileClassification.CONFIG
    if filename.startswith("tsconfig") and filename.endswith(".json"):
        return FileClassification.CONFIG
    if pure.suffix.casefold() in (".md", ".mdx") or filename.startswith("readme"):
        return FileClassification.DOCUMENTATION
    if _language(path) in {"JavaScript", "TypeScript", "CSS", "HTML", "SCSS"}:
        return FileClassification.SOURCE
    if any(part in {"src", "app", "lib"} for part in parts[:-1]):
        return FileClassification.SOURCE
    return FileClassification.OTHER


def _is_test_path(path: str) -> bool:
    pure = PurePosixPath(path)
    parts = {part.casefold() for part in pure.parts[:-1]}
    filename = pure.name.casefold()
    return bool(parts & {"test", "tests", "__tests__"}) or any(
        marker in filename for marker in (".test.", ".spec.")
    )


def _package_roots(entries: list[RepositorySnapshotEntry]) -> list[str]:
    roots = {
        _directory(entry.path)
        for entry in entries
        if PurePosixPath(entry.path).name.casefold() == "package.json"
    }
    return sorted(roots, key=lambda value: (len(PurePosixPath(value).parts), value))


def _directory(path: str) -> str:
    directory = str(PurePosixPath(path).parent)
    return "" if directory == "." else directory


def _nearest_package(path: str, roots: list[str]) -> str | None:
    matches = [root for root in roots if not root or path.startswith(root + "/")]
    return max(matches, key=len) if matches else None


def _metadata_for(
    entry: RepositorySnapshotEntry,
    raw: bytes,
    text: str,
    *,
    package_roots: list[str],
    max_signals: int,
) -> FileMetadata:
    pure = PurePosixPath(entry.path)
    language = _language(entry.path)
    symbols: list[str] = []
    imports: list[str] = []
    signals_truncated = False
    if language in {"JavaScript", "TypeScript"}:
        symbols, symbols_truncated = _extract_matches(text, SYMBOL_PATTERNS, max_signals)
        imports, imports_truncated = _extract_matches(text, IMPORT_PATTERNS, max_signals)
        signals_truncated = symbols_truncated or imports_truncated
    references = sorted({value for value in imports if value.startswith(("./", "../"))})
    directory = str(pure.parent)
    if directory == ".":
        directory = ""
    return FileMetadata(
        path=entry.path,
        filename=pure.name,
        extension=pure.suffix.casefold(),
        directory=directory,
        blob_sha=entry.sha,
        size_bytes=len(raw),
        language=language,
        classification=_classification(entry.path),
        package_root=_nearest_package(entry.path, package_roots),
        symbols=symbols,
        imports=imports,
        references=references,
        signals_truncated=signals_truncated,
    )


def _extract_matches(
    text: str,
    patterns: tuple[re.Pattern[str], ...],
    limit: int,
) -> tuple[list[str], bool]:
    values: set[str] = set()
    truncated = False
    for pattern in patterns:
        for match in pattern.finditer(text):
            values.add(match.group(1))
            if len(values) > limit:
                truncated = True
                break
        if truncated:
            break
    return sorted(values)[:limit], truncated


def _build_structure(
    files: list[FileMetadata],
    decoded_files: dict[str, str],
) -> tuple[RepositoryStructure, int]:
    language_counts: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    manifests: list[str] = []
    configs: list[str] = []
    source_directories: set[str] = set()
    test_directories: set[str] = set()
    framework_evidence: dict[str, set[str]] = defaultdict(set)
    parser_failures = 0

    for item in files:
        if item.language is not None:
            language_counts[item.language][0] += 1
            language_counts[item.language][1] += item.size_bytes
        if item.classification is FileClassification.MANIFEST:
            manifests.append(item.path)
        if item.classification is FileClassification.CONFIG:
            configs.append(item.path)
        if item.classification is FileClassification.SOURCE and item.directory:
            source_directories.add(item.directory)
        if item.classification is FileClassification.TEST and item.directory:
            test_directories.add(item.directory)

    package_roots = sorted(
        {item.directory for item in files if item.filename.casefold() == "package.json"},
        key=lambda value: (len(PurePosixPath(value).parts), value),
    )
    workspace_evidence: set[str] = set()
    for path in manifests:
        if PurePosixPath(path).name.casefold() == "pnpm-workspace.yaml":
            workspace_evidence.add(path)
        if PurePosixPath(path).name.casefold() != "package.json":
            continue
        try:
            parsed = json.loads(decoded_files[path])
            if not isinstance(parsed, dict):
                raise ValueError
        except (KeyError, TypeError, ValueError, json.JSONDecodeError):
            parser_failures += 1
            continue
        if "workspaces" in parsed:
            workspace_evidence.add(path)
        dependencies: dict[str, Any] = {}
        for key in ("dependencies", "devDependencies", "peerDependencies"):
            value = parsed.get(key)
            if isinstance(value, dict):
                dependencies.update(value)
        for package, framework in FRAMEWORK_PACKAGES.items():
            if package in dependencies:
                framework_evidence[framework].add(path)

    nested_packages = [root for root in package_roots if root]
    if len(nested_packages) > 1:
        workspace_evidence.update(f"{root}/package.json" for root in nested_packages)

    return (
        RepositoryStructure(
            languages=[
                LanguageSummary(
                    language=language,
                    file_count=counts[0],
                    bytes_indexed=counts[1],
                )
                for language, counts in sorted(language_counts.items())
            ],
            frameworks=[
                FrameworkEvidence(
                    framework=framework,
                    evidence_paths=sorted(paths),
                )
                for framework, paths in sorted(framework_evidence.items())
            ],
            manifest_paths=sorted(manifests),
            config_paths=sorted(configs),
            source_directories=sorted(source_directories),
            test_directories=sorted(test_directories),
            package_roots=package_roots,
            workspace_like=bool(workspace_evidence),
            workspace_evidence=sorted(workspace_evidence),
        ),
        parser_failures,
    )


def _content_digest(
    *,
    target: PreparedRepositoryTarget,
    tree_sha: str,
    limits: RepositoryIndexLimits,
    files: list[FileMetadata],
    structure: RepositoryStructure,
    statistics: dict[str, Any],
) -> str:
    canonical = {
        "schema_version": 1,
        "analyzer_version": "repository-index-v1",
        "limits": limits.model_dump(mode="json"),
        "repository_id": str(target.repository_id),
        "base_sha": target.base_sha,
        "tree_sha": tree_sha,
        "files": [item.model_dump(mode="json") for item in files],
        "structure": structure.model_dump(mode="json"),
        "statistics": statistics,
    }
    rendered = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(rendered.encode("utf-8")).hexdigest()
