from __future__ import annotations

from typing import Any

from app.planner.contracts import (
    CodeChangeProposal,
    ImplementationPlan,
    ListFilesArguments,
    LookupReferencesArguments,
    PatchOperation,
    PatchOperationKind,
    PlannerFailure,
    PlanPathKind,
    ReadFileArguments,
    SearchCodeArguments,
    SubmitProposalArguments,
)
from app.repository_intelligence.context_engine import reference_graph
from app.repository_intelligence.contracts import (
    FileMetadata,
    RepositoryIndex,
    RepositorySnapshotEntry,
    RepositorySnapshotReadError,
    RepositorySnapshotSource,
)
from app.repository_intelligence.ignore import (
    has_known_binary_extension,
    is_noise_path,
    looks_binary,
)


class PlannerRepositoryTools:
    """Read-only tools over one immutable, indexed repository snapshot."""

    def __init__(
        self,
        repository_index: RepositoryIndex,
        source: RepositorySnapshotSource,
        *,
        max_files_read: int,
        max_total_read_characters: int,
        max_proposal_characters: int,
    ) -> None:
        self.index = repository_index
        self.source = source
        self.max_files_read = max_files_read
        self.max_total_read_characters = max_total_read_characters
        self.max_proposal_characters = max_proposal_characters
        self.by_path = {item.path: item for item in repository_index.files}
        self.outgoing, self.incoming = reference_graph(repository_index)
        self.read_paths: set[str] = set()
        self.total_read_characters = 0

    def list_files(self, arguments: ListFilesArguments) -> dict[str, Any]:
        prefix = arguments.prefix
        matches = [
            item
            for item in self.index.files
            if not prefix or item.path == prefix or item.path.startswith(prefix + "/")
        ]
        matches.sort(key=lambda item: item.path)
        limited = matches[: arguments.limit]
        return {
            "files": [
                {
                    "path": item.path,
                    "blob_sha": item.blob_sha,
                    "size_bytes": item.size_bytes,
                    "classification": item.classification.value,
                    "language": item.language,
                }
                for item in limited
            ],
            "truncated": len(matches) > len(limited),
        }

    async def read_file(self, arguments: ReadFileArguments) -> dict[str, Any]:
        item = self._existing(arguments.path)
        if item.path not in self.read_paths and len(self.read_paths) >= self.max_files_read:
            raise PlannerFailure("PLANNER_FILE_READ_LIMIT")
        remaining = self.max_total_read_characters - self.total_read_characters
        if remaining <= 0:
            raise PlannerFailure("PLANNER_READ_BUDGET_EXCEEDED")
        requested = min(arguments.max_characters, remaining)
        entry = RepositorySnapshotEntry(
            path=item.path,
            mode="100644",
            object_type="blob",
            sha=item.blob_sha,
            size_bytes=item.size_bytes,
        )
        try:
            raw = await self.source.read_blob(entry)
        except RepositorySnapshotReadError as exc:
            raise PlannerFailure("PLANNER_REPOSITORY_READ_FAILED") from exc
        if looks_binary(raw):
            raise PlannerFailure("PLANNER_BINARY_FILE_REJECTED")
        try:
            decoded = raw.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise PlannerFailure("PLANNER_NON_UTF8_FILE_REJECTED") from exc
        content = decoded[:requested]
        self.total_read_characters += len(content)
        self.read_paths.add(item.path)
        return {
            "path": item.path,
            "blob_sha": item.blob_sha,
            "content": content,
            "truncated": len(decoded) > len(content),
        }

    def search_code(self, arguments: SearchCodeArguments) -> dict[str, Any]:
        query = arguments.query.casefold()
        scored: list[tuple[int, str, dict[str, Any]]] = []
        for item in self.index.files:
            fields = [
                item.path,
                item.filename,
                *item.symbols,
                *item.imports,
                *item.references,
            ]
            matching = [value for value in fields if query in value.casefold()]
            if not matching:
                continue
            path_score = 2 if query in item.path.casefold() else 0
            scored.append(
                (
                    -(len(matching) + path_score),
                    item.path,
                    {
                        "path": item.path,
                        "blob_sha": item.blob_sha,
                        "matches": sorted(set(matching))[:10],
                    },
                )
            )
        scored.sort(key=lambda value: (value[0], value[1]))
        results = [value[2] for value in scored[: arguments.limit]]
        return {"results": results, "truncated": len(scored) > len(results)}

    def lookup_references(self, arguments: LookupReferencesArguments) -> dict[str, Any]:
        self._existing(arguments.path)
        outgoing = self.outgoing.get(arguments.path, [])[: arguments.limit]
        incoming = self.incoming.get(arguments.path, [])[: arguments.limit]
        return {
            "path": arguments.path,
            "outgoing": outgoing,
            "incoming": incoming,
            "truncated": (
                len(self.outgoing.get(arguments.path, [])) > len(outgoing)
                or len(self.incoming.get(arguments.path, [])) > len(incoming)
            ),
        }

    def validate_submission(
        self, arguments: SubmitProposalArguments
    ) -> tuple[ImplementationPlan, CodeChangeProposal]:
        declared: dict[str, PlanPathKind] = {}
        for step in arguments.plan.steps:
            for path in step.paths:
                prior = declared.setdefault(path.path, path.kind)
                if prior is not path.kind:
                    raise PlannerFailure("PLANNER_PATH_KIND_CONFLICT")
                self._validate_declared_path(path.path, path.kind)

        total_characters = 0
        normalized_operations: list[PatchOperation] = []
        for operation in arguments.proposal.operations:
            expected_kind = (
                PlanPathKind.NEW
                if operation.operation is PatchOperationKind.ADD
                else PlanPathKind.EXISTING
            )
            if declared.get(operation.path) is not expected_kind:
                raise PlannerFailure("PLANNER_PROPOSAL_PATH_UNDECLARED")
            if expected_kind is PlanPathKind.EXISTING:
                item = self._existing(operation.path)
                if item.blob_sha != operation.base_blob_sha:
                    raise PlannerFailure("PLANNER_BASE_BLOB_MISMATCH")
                if operation.path not in self.read_paths:
                    raise PlannerFailure("PLANNER_PROPOSAL_FILE_NOT_READ")
            else:
                self._validate_declared_path(operation.path, expected_kind)
            content = operation.replacement_content
            if content is not None:
                content = content.replace("\r\n", "\n").replace("\r", "\n")
                total_characters += len(content)
            normalized_operations.append(
                PatchOperation(
                    operation=operation.operation,
                    path=operation.path,
                    base_blob_sha=operation.base_blob_sha,
                    replacement_content=content,
                    justification=operation.justification,
                )
            )
        if total_characters > self.max_proposal_characters:
            raise PlannerFailure("PLANNER_PROPOSAL_BUDGET_EXCEEDED")
        return arguments.plan, CodeChangeProposal(
            summary=arguments.proposal.summary,
            operations=normalized_operations,
        )

    def _existing(self, path: str) -> FileMetadata:
        item = self.by_path.get(path)
        if item is None:
            raise PlannerFailure("PLANNER_EXISTING_PATH_NOT_FOUND")
        return item

    def _validate_declared_path(self, path: str, kind: PlanPathKind) -> None:
        exists = path in self.by_path
        if kind is PlanPathKind.EXISTING and not exists:
            raise PlannerFailure("PLANNER_EXISTING_PATH_NOT_FOUND")
        if kind is PlanPathKind.NEW:
            if exists:
                raise PlannerFailure("PLANNER_NEW_PATH_ALREADY_EXISTS")
            if is_noise_path(path) or has_known_binary_extension(path):
                raise PlannerFailure("PLANNER_NEW_PATH_FORBIDDEN")
