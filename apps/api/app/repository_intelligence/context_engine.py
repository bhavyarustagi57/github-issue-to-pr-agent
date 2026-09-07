from __future__ import annotations

import hashlib
import json
import re
import time
import unicodedata
from dataclasses import dataclass, field
from enum import Enum
from pathlib import PurePosixPath
from uuid import UUID

from pydantic import BaseModel

from app.repository_intelligence.context_contracts import (
    ConfidenceLevel,
    ContextBudgetUsage,
    ContextRetrievalArtifact,
    ContextRetrievalConfig,
    ContextRetrievalStatistics,
    ContextSelectionStatus,
    ExpansionStatistics,
    IssueRetrievalSignals,
    PreparedIssueContext,
    RankedContextCandidate,
    RankingSignal,
    RetrievalSignalKind,
    SelectedContextItem,
)
from app.repository_intelligence.contracts import (
    FileClassification,
    FileMetadata,
    RepositoryIndex,
    RepositoryIndexStatus,
)

WORD_PATTERN = re.compile(r"[A-Za-z_$][A-Za-z0-9_$.-]*")
PATH_PATTERN = re.compile(r"[A-Za-z0-9_.$@-]+(?:/[A-Za-z0-9_.$@-]+)+")
FILENAME_PATTERN = re.compile(r"(?<![/\w])[A-Za-z0-9_$@-]+\.[A-Za-z0-9]{1,12}\b")
CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")

STOP_WORDS = frozenset(
    {
        "about",
        "after",
        "again",
        "also",
        "and",
        "app",
        "apps",
        "are",
        "before",
        "but",
        "can",
        "change",
        "code",
        "does",
        "file",
        "fix",
        "for",
        "from",
        "have",
        "into",
        "index",
        "issue",
        "lib",
        "make",
        "not",
        "please",
        "repository",
        "should",
        "src",
        "that",
        "the",
        "then",
        "this",
        "update",
        "use",
        "was",
        "when",
        "with",
    }
)

TEST_TERMS = frozenset({"assert", "spec", "test", "tests", "testing", "vitest", "jest"})
CONFIG_TERMS = frozenset({"config", "configuration", "eslint", "prettier", "tsconfig", "vite"})
MANIFEST_TERMS = frozenset(
    {"dependency", "dependencies", "manifest", "package", "packages", "workspace", "workspaces"}
)
SOURCE_EXTENSIONS = (".ts", ".tsx", ".js", ".jsx", ".mts", ".mjs", ".cjs")


@dataclass
class _CandidateEvidence:
    file: FileMetadata
    signals: dict[tuple[RetrievalSignalKind, str], RankingSignal] = field(default_factory=dict)
    expansion_sources: set[str] = field(default_factory=set)

    @property
    def score(self) -> int:
        return sum(signal.contribution for signal in self.signals.values())

    def add(self, kind: RetrievalSignalKind, value: str, contribution: int) -> None:
        key = (kind, value)
        current = self.signals.get(key)
        if current is None or contribution > current.contribution:
            self.signals[key] = RankingSignal(
                kind=kind,
                value=value[:1_024],
                contribution=contribution,
            )


class IssueContextRetriever:
    """Deterministically rank and budget repository-index files for one prepared issue."""

    def __init__(self, config: ContextRetrievalConfig | None = None) -> None:
        self.config = config or ContextRetrievalConfig()

    def retrieve(
        self,
        issue: PreparedIssueContext,
        repository_index: RepositoryIndex,
    ) -> ContextRetrievalArtifact:
        started = time.perf_counter()
        self._validate_bindings(issue, repository_index)
        signals = _extract_issue_signals(issue, self.config.max_issue_terms)
        issue_digest = _issue_digest(issue)
        evidence = self._direct_candidates(signals, repository_index)
        direct_candidates = len(evidence)
        expansion, expansion_limited = self._expand(evidence, repository_index)
        weak_evidence = not evidence
        if weak_evidence:
            self._add_structural_fallback(evidence, repository_index)

        ordered = sorted(evidence.values(), key=lambda item: (-item.score, item.file.path))
        candidates_before_limit = len(ordered)
        candidate_limited = len(ordered) > self.config.max_candidates
        ordered = ordered[: self.config.max_candidates]
        selected_paths, budget_reasons, budget = self._apply_budget(
            ordered, len(repository_index.files)
        )

        ranked = [
            self._ranked_candidate(item, rank, item.file.path in selected_paths)
            for rank, item in enumerate(ordered, start=1)
        ]
        selected = [
            SelectedContextItem(
                selection_order=order,
                path=item.path,
                blob_sha=item.blob_sha,
                rank=item.rank,
                relevance_score=item.relevance_score,
                confidence=item.confidence,
                relevance_reason=item.relevance_reason,
                principal_signals=item.principal_signals,
                estimated_bytes=item.estimated_bytes,
                estimated_tokens=item.estimated_tokens,
            )
            for order, item in enumerate(
                (candidate for candidate in ranked if candidate.selected), start=1
            )
        ]

        partial_reasons = set(budget_reasons)
        if repository_index.status is RepositoryIndexStatus.PARTIAL:
            partial_reasons.add("SOURCE_INDEX_PARTIAL")
        if weak_evidence:
            partial_reasons.add("WEAK_ISSUE_EVIDENCE")
        if candidate_limited:
            partial_reasons.add("CANDIDATE_LIMIT")
        if expansion_limited:
            partial_reasons.add("EXPANSION_LIMIT")
        statistics = ContextRetrievalStatistics(
            direct_candidates=direct_candidates,
            candidates_before_limit=candidates_before_limit,
            duration_ms=max(0, int((time.perf_counter() - started) * 1_000)),
        )
        artifact_values = {
            "preparation_id": issue.preparation_id,
            "repository_id": issue.repository_id,
            "base_sha": issue.base_sha,
            "github_issue_id": issue.github_issue_id,
            "issue_number": issue.issue_number,
            "issue_content_digest": issue_digest,
            "repository_index_schema_version": repository_index.schema_version,
            "repository_index_analyzer_version": repository_index.analyzer_version,
            "repository_index_digest": repository_index.content_digest,
            "source_index_status": repository_index.status,
            "config": self.config,
            "issue_signals": signals,
            "status": (
                ContextSelectionStatus.PARTIAL
                if partial_reasons
                else ContextSelectionStatus.COMPLETE
            ),
            "partial_reasons": sorted(partial_reasons),
            "weak_evidence": weak_evidence,
            "ranked_candidates": ranked,
            "selected_context": selected,
            "budget": budget,
            "expansion": expansion,
            "statistics": statistics,
        }
        result_digest = _result_digest(artifact_values)
        return ContextRetrievalArtifact.model_validate(
            {**artifact_values, "result_digest": result_digest}
        )

    @staticmethod
    def _validate_bindings(issue: PreparedIssueContext, repository_index: RepositoryIndex) -> None:
        if issue.preparation_id != repository_index.preparation_id:
            raise ValueError("issue and repository index preparation do not match")
        if issue.repository_id != repository_index.repository_id:
            raise ValueError("issue and repository index repository do not match")
        if issue.base_sha != repository_index.base_sha:
            raise ValueError("issue and repository index base SHA do not match")
        if repository_index.schema_version != 1 or repository_index.analyzer_version != (
            "repository-index-v1"
        ):
            raise ValueError("unsupported repository index contract")

    def _direct_candidates(
        self,
        issue: IssueRetrievalSignals,
        repository_index: RepositoryIndex,
    ) -> dict[str, _CandidateEvidence]:
        candidates: dict[str, _CandidateEvidence] = {}
        framework_paths = _framework_paths(issue, repository_index)
        term_set = set(issue.terms)
        identifier_set = set(issue.identifiers)
        path_set = set(issue.explicit_paths)
        filename_set = set(issue.explicit_filenames)
        extension_set = set(issue.extensions)
        weights = self.config.weights

        for item in repository_index.files:
            current = _CandidateEvidence(file=item)
            path = item.path.casefold()
            filename = item.filename.casefold()
            if path in path_set:
                current.add(RetrievalSignalKind.EXACT_PATH, item.path, weights.exact_path)
            if filename in filename_set:
                current.add(
                    RetrievalSignalKind.EXACT_FILENAME,
                    item.filename,
                    weights.exact_filename,
                )
            symbol_matches = sorted(
                {symbol for symbol in item.symbols if symbol.casefold() in identifier_set}
            )[:3]
            for symbol in symbol_matches:
                current.add(RetrievalSignalKind.SYMBOL, symbol, weights.symbol_match)
            path_overlap = sorted(_meaningful_tokens(item.path) & term_set)[:3]
            for term in path_overlap:
                current.add(RetrievalSignalKind.PATH_TERMS, term, weights.path_term)
            module_overlap: set[str] = set()
            for module in item.imports:
                module_overlap.update(_meaningful_tokens(module) & term_set)
            for term in sorted(module_overlap)[:3]:
                current.add(RetrievalSignalKind.MODULE_TERMS, term, weights.module_term)
            if item.extension and item.extension in extension_set:
                current.add(
                    RetrievalSignalKind.EXTENSION,
                    item.extension,
                    weights.extension_match,
                )
            for framework in framework_paths.get(item.path, []):
                current.add(
                    RetrievalSignalKind.FRAMEWORK,
                    framework,
                    weights.framework_match,
                )
            if issue.test_intent and item.classification is FileClassification.TEST:
                current.add(RetrievalSignalKind.FILE_ROLE, "test", weights.role_match)
            if issue.config_intent and item.classification is FileClassification.CONFIG:
                current.add(RetrievalSignalKind.FILE_ROLE, "config", weights.role_match)
            if issue.manifest_intent and item.classification is FileClassification.MANIFEST:
                current.add(RetrievalSignalKind.FILE_ROLE, "manifest", weights.role_match)
            if item.package_root:
                package_overlap = sorted(_meaningful_tokens(item.package_root) & term_set)[:2]
                for term in package_overlap:
                    current.add(
                        RetrievalSignalKind.PATH_TERMS,
                        f"package:{term}",
                        weights.path_term,
                    )
            if current.score > 0:
                candidates[item.path] = current
        return candidates

    def _expand(
        self,
        candidates: dict[str, _CandidateEvidence],
        repository_index: RepositoryIndex,
    ) -> tuple[ExpansionStatistics, bool]:
        direct_seeds = sorted(candidates.values(), key=lambda item: (-item.score, item.file.path))[
            : self.config.max_expansion_seeds
        ]
        relation_files = sorted(repository_index.files, key=lambda item: item.path)
        relationship_scan_limited = len(relation_files) > self.config.max_relationship_files
        relation_files = relation_files[: self.config.max_relationship_files]
        by_path = {item.path: item for item in relation_files}
        outgoing, incoming = _reference_graph(relation_files, by_path)
        test_groups = _test_groups(relation_files)
        relationships_considered = 0
        candidates_added = 0
        expanded_paths: set[str] = set()
        edge_limit_reached = False

        for seed in direct_seeds:
            neighbors = _neighbors(
                seed.file, relation_files, by_path, outgoing, incoming, test_groups
            )
            per_seed = 0
            for path, kind in neighbors:
                if relationships_considered >= self.config.max_expansion_edges:
                    edge_limit_reached = True
                    break
                relationships_considered += 1
                if per_seed >= self.config.max_neighbors_per_seed:
                    edge_limit_reached = True
                    break
                neighbor = by_path[path]
                contribution = _expansion_weight(kind, self.config)
                current = candidates.get(path)
                if current is None:
                    current = _CandidateEvidence(file=neighbor)
                    candidates[path] = current
                    candidates_added += 1
                    expanded_paths.add(path)
                current.add(kind, seed.file.path, contribution)
                current.expansion_sources.add(seed.file.path)
                per_seed += 1
            if edge_limit_reached and relationships_considered >= self.config.max_expansion_edges:
                break

        limit_reached = relationship_scan_limited or edge_limit_reached
        return (
            ExpansionStatistics(
                seed_count=len(direct_seeds),
                relationships_considered=relationships_considered,
                candidates_added=candidates_added,
                expanded_paths=sorted(expanded_paths),
                limit_reached=limit_reached,
            ),
            limit_reached,
        )

    def _add_structural_fallback(
        self,
        candidates: dict[str, _CandidateEvidence],
        repository_index: RepositoryIndex,
    ) -> None:
        priority = {
            FileClassification.MANIFEST: 0,
            FileClassification.CONFIG: 1,
            FileClassification.SOURCE: 2,
            FileClassification.TEST: 3,
            FileClassification.DOCUMENTATION: 4,
            FileClassification.OTHER: 5,
        }
        ordered = sorted(
            repository_index.files,
            key=lambda item: (priority[item.classification], item.path),
        )
        fallback: list[FileMetadata] = []
        seen_roles: set[FileClassification] = set()
        for item in ordered:
            if item.classification in seen_roles:
                continue
            fallback.append(item)
            seen_roles.add(item.classification)
            if len(fallback) >= self.config.max_weak_fallback_files:
                break
        if len(fallback) < self.config.max_weak_fallback_files:
            chosen_paths = {item.path for item in fallback}
            fallback.extend(item for item in ordered if item.path not in chosen_paths)
            fallback = fallback[: self.config.max_weak_fallback_files]
        for item in fallback:
            current = _CandidateEvidence(file=item)
            current.add(RetrievalSignalKind.STRUCTURAL_FALLBACK, item.classification.value, 0)
            candidates[item.path] = current

    def _apply_budget(
        self,
        ordered: list[_CandidateEvidence],
        files_considered: int,
    ) -> tuple[set[str], set[str], ContextBudgetUsage]:
        selected: set[str] = set()
        selected_bytes = 0
        selected_tokens = 0
        excluded = 0
        reasons: set[str] = set()
        for candidate in ordered:
            size = candidate.file.size_bytes
            tokens = _estimated_tokens(size, self.config.bytes_per_estimated_token)
            if len(selected) >= self.config.max_selected_files:
                excluded += 1
                reasons.add("FILE_COUNT_BUDGET")
                continue
            if selected_bytes + size > self.config.max_selected_bytes:
                excluded += 1
                reasons.add("BYTE_BUDGET")
                continue
            if selected_tokens + tokens > self.config.max_estimated_tokens:
                excluded += 1
                reasons.add("TOKEN_BUDGET")
                continue
            selected.add(candidate.file.path)
            selected_bytes += size
            selected_tokens += tokens
        budget = ContextBudgetUsage(
            max_files=self.config.max_selected_files,
            max_bytes=self.config.max_selected_bytes,
            max_estimated_tokens=self.config.max_estimated_tokens,
            files_considered=files_considered,
            candidates_ranked=len(ordered),
            files_selected=len(selected),
            files_excluded_by_budget=excluded,
            selected_bytes=selected_bytes,
            selected_estimated_tokens=selected_tokens,
            remaining_files=self.config.max_selected_files - len(selected),
            remaining_bytes=self.config.max_selected_bytes - selected_bytes,
            remaining_estimated_tokens=self.config.max_estimated_tokens - selected_tokens,
            truncated=excluded > 0,
        )
        return selected, reasons, budget

    def _ranked_candidate(
        self,
        evidence: _CandidateEvidence,
        rank: int,
        selected: bool,
    ) -> RankedContextCandidate:
        ordered_signals = sorted(
            evidence.signals.values(),
            key=lambda signal: (-signal.contribution, signal.kind.value, signal.value),
        )[: self.config.max_signals_per_candidate]
        confidence, confidence_score = _confidence(evidence.score, self.config)
        return RankedContextCandidate(
            path=evidence.file.path,
            blob_sha=evidence.file.blob_sha,
            classification=evidence.file.classification,
            package_root=evidence.file.package_root,
            rank=rank,
            relevance_score=evidence.score,
            confidence=confidence,
            confidence_score=confidence_score,
            relevance_reason=_reason(ordered_signals),
            principal_signals=ordered_signals,
            expanded=bool(evidence.expansion_sources),
            expansion_sources=sorted(evidence.expansion_sources),
            estimated_bytes=evidence.file.size_bytes,
            estimated_tokens=_estimated_tokens(
                evidence.file.size_bytes, self.config.bytes_per_estimated_token
            ),
            selected=selected,
        )


def _extract_issue_signals(issue: PreparedIssueContext, max_terms: int) -> IssueRetrievalSignals:
    combined = "\n".join([issue.title, issue.body or "", *issue.labels])
    normalized = unicodedata.normalize("NFKC", combined)
    folded = normalized.casefold().replace("\\", "/")
    paths = sorted({match.group(0).strip("./") for match in PATH_PATTERN.finditer(folded)})[
        :max_terms
    ]
    filenames = sorted({match.group(0) for match in FILENAME_PATTERN.finditer(folded)})[:max_terms]
    identifiers = sorted(
        {
            token.casefold()
            for token in WORD_PATTERN.findall(normalized)
            if len(token) >= 3 and token.casefold() not in STOP_WORDS
        }
    )[:max_terms]
    terms = sorted(_meaningful_tokens(normalized))[:max_terms]
    extensions = sorted(
        {
            PurePosixPath(filename).suffix.casefold()
            for filename in filenames
            if PurePosixPath(filename).suffix
        }
    )[:max_terms]
    term_set = set(terms)
    return IssueRetrievalSignals(
        terms=terms,
        identifiers=identifiers,
        explicit_paths=paths,
        explicit_filenames=filenames,
        extensions=extensions,
        test_intent=bool(term_set & TEST_TERMS),
        config_intent=bool(term_set & CONFIG_TERMS),
        manifest_intent=bool(term_set & MANIFEST_TERMS),
    )


def _meaningful_tokens(value: str) -> set[str]:
    separated = CAMEL_BOUNDARY.sub(" ", unicodedata.normalize("NFKC", value))
    tokens = {
        token.casefold().strip(".-")
        for token in WORD_PATTERN.findall(separated)
        if len(token.strip(".-")) >= 3
    }
    return {token for token in tokens if token and token not in STOP_WORDS}


def _framework_paths(
    issue: IssueRetrievalSignals,
    repository_index: RepositoryIndex,
) -> dict[str, list[str]]:
    terms = set(issue.terms) | set(issue.identifiers)
    result: dict[str, list[str]] = {}
    for framework in repository_index.structure.frameworks:
        framework_terms = _meaningful_tokens(framework.framework)
        if terms & framework_terms:
            for path in framework.evidence_paths:
                result.setdefault(path, []).append(framework.framework)
    return result


def _reference_graph(
    files: list[FileMetadata],
    by_path: dict[str, FileMetadata],
) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    outgoing: dict[str, set[str]] = {}
    incoming: dict[str, set[str]] = {}
    for item in files:
        for reference in item.references:
            resolved = _resolve_reference(item.path, reference, by_path)
            if resolved is None:
                continue
            outgoing.setdefault(item.path, set()).add(resolved)
            incoming.setdefault(resolved, set()).add(item.path)
    return (
        {path: sorted(values) for path, values in outgoing.items()},
        {path: sorted(values) for path, values in incoming.items()},
    )


def reference_graph(
    repository_index: RepositoryIndex,
) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """Expose the Phase 4 deterministic reference graph without changing its ranking logic."""

    by_path = {item.path: item for item in repository_index.files}
    return _reference_graph(repository_index.files, by_path)


def _resolve_reference(
    source_path: str,
    reference: str,
    by_path: dict[str, FileMetadata],
) -> str | None:
    if not reference.startswith(("./", "../")):
        return None
    parts = list(PurePosixPath(source_path).parent.parts)
    for part in reference.split("/"):
        if part in ("", "."):
            continue
        if part == "..":
            if not parts:
                return None
            parts.pop()
            continue
        parts.append(part)
    base = "/".join(parts)
    variants = [base]
    if not PurePosixPath(base).suffix:
        variants.extend(base + extension for extension in SOURCE_EXTENSIONS)
        variants.extend(base + "/index" + extension for extension in SOURCE_EXTENSIONS)
    return next((variant for variant in variants if variant in by_path), None)


def _test_groups(files: list[FileMetadata]) -> dict[str, list[str]]:
    groups: dict[str, list[str]] = {}
    for item in files:
        stem = PurePosixPath(item.filename).stem.casefold()
        stem = re.sub(r"\.(?:test|spec)$", "", stem)
        groups.setdefault(stem, []).append(item.path)
    return {key: sorted(paths) for key, paths in groups.items()}


def _neighbors(
    seed: FileMetadata,
    relation_files: list[FileMetadata],
    by_path: dict[str, FileMetadata],
    outgoing: dict[str, list[str]],
    incoming: dict[str, list[str]],
    test_groups: dict[str, list[str]],
) -> list[tuple[str, RetrievalSignalKind]]:
    neighbors: dict[str, RetrievalSignalKind] = {}
    for path in outgoing.get(seed.path, []):
        neighbors[path] = RetrievalSignalKind.REFERENCE_NEIGHBOR
    for path in incoming.get(seed.path, []):
        neighbors.setdefault(path, RetrievalSignalKind.DEPENDENT_NEIGHBOR)
    stem = re.sub(r"\.(?:test|spec)$", "", PurePosixPath(seed.filename).stem.casefold())
    for path in test_groups.get(stem, []):
        if path == seed.path:
            continue
        other = by_path[path]
        if {seed.classification, other.classification} & {FileClassification.TEST} and (
            seed.classification is FileClassification.TEST
            or other.classification is FileClassification.TEST
        ):
            neighbors[path] = RetrievalSignalKind.TEST_PROXIMITY
    if seed.package_root is not None:
        same_package = [
            item
            for item in relation_files
            if item.path != seed.path and item.package_root == seed.package_root
        ]
        if seed.classification in {FileClassification.MANIFEST, FileClassification.CONFIG}:
            same_package = [
                item
                for item in same_package
                if item.classification in {FileClassification.SOURCE, FileClassification.TEST}
            ]
        else:
            same_package = [
                item
                for item in same_package
                if item.classification in {FileClassification.MANIFEST, FileClassification.CONFIG}
            ]
        for item in sorted(same_package, key=lambda value: value.path):
            neighbors.setdefault(item.path, RetrievalSignalKind.PACKAGE_PROXIMITY)
    priority = {
        RetrievalSignalKind.TEST_PROXIMITY: 0,
        RetrievalSignalKind.REFERENCE_NEIGHBOR: 1,
        RetrievalSignalKind.DEPENDENT_NEIGHBOR: 2,
        RetrievalSignalKind.PACKAGE_PROXIMITY: 3,
    }
    return sorted(neighbors.items(), key=lambda item: (priority[item[1]], item[0]))


def _expansion_weight(kind: RetrievalSignalKind, config: ContextRetrievalConfig) -> int:
    if kind is RetrievalSignalKind.TEST_PROXIMITY:
        return config.weights.test_proximity
    if kind is RetrievalSignalKind.PACKAGE_PROXIMITY:
        return config.weights.package_proximity
    if kind is RetrievalSignalKind.DEPENDENT_NEIGHBOR:
        return config.weights.reverse_reference_neighbor
    return config.weights.reference_neighbor


def _confidence(score: int, config: ContextRetrievalConfig) -> tuple[ConfidenceLevel, float]:
    if score <= 0:
        return ConfidenceLevel.NONE, 0.0
    normalized = round(min(1.0, score / config.high_confidence_score), 3)
    if score >= config.high_confidence_score:
        return ConfidenceLevel.HIGH, normalized
    if score >= config.medium_confidence_score:
        return ConfidenceLevel.MEDIUM, normalized
    return ConfidenceLevel.LOW, normalized


def _reason(signals: list[RankingSignal]) -> str:
    descriptions = {
        RetrievalSignalKind.EXACT_PATH: "The issue names this exact path",
        RetrievalSignalKind.EXACT_FILENAME: "The issue names this filename",
        RetrievalSignalKind.SYMBOL: "This file defines an identifier named by the issue",
        RetrievalSignalKind.PATH_TERMS: "Its path overlaps meaningful issue terms",
        RetrievalSignalKind.MODULE_TERMS: "Its module metadata overlaps issue terms",
        RetrievalSignalKind.EXTENSION: "Its file type is explicitly mentioned",
        RetrievalSignalKind.FRAMEWORK: "It is evidence for a framework named by the issue",
        RetrievalSignalKind.FILE_ROLE: "Its repository role matches the issue",
        RetrievalSignalKind.REFERENCE_NEIGHBOR: "It is directly related by an indexed reference",
        RetrievalSignalKind.DEPENDENT_NEIGHBOR: "It directly references a strongly matched file",
        RetrievalSignalKind.TEST_PROXIMITY: "It is a nearby source/test counterpart",
        RetrievalSignalKind.PACKAGE_PROXIMITY: "It is a bounded neighbor in the same package",
        RetrievalSignalKind.STRUCTURAL_FALLBACK: (
            "It is a bounded structural fallback because issue evidence is weak"
        ),
    }
    chosen: list[str] = []
    for signal in signals:
        description = descriptions[signal.kind]
        if description not in chosen:
            chosen.append(description)
        if len(chosen) == 2:
            break
    return "; ".join(chosen) + "."


def _estimated_tokens(size_bytes: int, bytes_per_token: int) -> int:
    return max(1, (size_bytes + bytes_per_token - 1) // bytes_per_token)


def _issue_digest(issue: PreparedIssueContext) -> str:
    canonical = {
        "github_issue_id": issue.github_issue_id,
        "issue_number": issue.issue_number,
        "title": unicodedata.normalize("NFKC", issue.title),
        "body": unicodedata.normalize("NFKC", issue.body or ""),
        "labels": sorted(unicodedata.normalize("NFKC", label) for label in issue.labels),
    }
    rendered = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(rendered.encode("utf-8")).hexdigest()


def _result_digest(values: dict[str, object]) -> str:
    canonical: dict[str, object] = {
        "schema_version": 1,
        "strategy_version": "issue-context-v1",
    }
    for key, value in values.items():
        if key == "statistics":
            assert isinstance(value, ContextRetrievalStatistics)
            canonical[key] = value.model_dump(mode="json", exclude={"duration_ms"})
        else:
            canonical[key] = _jsonable(value)
    rendered = json.dumps(canonical, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hashlib.sha256(rendered.encode("utf-8")).hexdigest()


def _jsonable(value: object) -> object:
    if isinstance(value, BaseModel):
        return value.model_dump(mode="json")
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, list):
        return [_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): _jsonable(item) for key, item in value.items()}
    return value
