from __future__ import annotations

import hashlib
import io
import tarfile

from sqlalchemy import select

from app.core.config import Settings
from app.db.session import Database
from app.events.publisher import OutboxPublisher
from app.github.service import GitHubConnectionService
from app.implementation.contracts import (
    SandboxCommandFinal,
    SandboxExecutionIdentity,
    SandboxOutputChunk,
)
from app.implementation.persistence import (
    CompleteImplementationAttempt,
    DatabaseExecutionSink,
    StaleImplementationWork,
)
from app.implementation.sandbox_client import SandboxControlClient, SandboxControlError
from app.models import (
    AgentRun,
    ImplementationAttempt,
    IssuePreparation,
    PlanningArtifactRecord,
    Repository,
)
from app.orchestration.contracts import (
    StageExecutionContext,
    StageExecutionFailure,
    StageExecutionResult,
)
from app.planner.contracts import PlanningArtifact, canonical_digest, normalize_repository_path
from app.repository_intelligence.contracts import PreparedRepositoryTarget
from app.repository_intelligence.github_source import GitHubRepositorySnapshotSource


class ImplementationStageHandler:
    capability_name = "implementation"

    def __init__(
        self, settings: Settings, database: Database, publisher: OutboxPublisher | None = None
    ) -> None:
        if not settings.sandbox_execution_is_configured():
            raise ValueError("sandbox execution control is not configured")
        assert settings.sandbox_control_url is not None
        assert settings.sandbox_control_token is not None
        self.settings = settings
        self.database = database
        self.publisher = publisher
        self.control_url = str(settings.sandbox_control_url)
        self.control_token = settings.sandbox_control_token.get_secret_value()

    async def execute(self, context: StageExecutionContext) -> StageExecutionResult:
        if context.stage.value != "IMPLEMENTING":
            raise StageExecutionFailure("IMPLEMENTATION_STAGE_INVALID", retryable=False)
        async with self.database.session() as session:
            attempt = await session.scalar(
                select(ImplementationAttempt).where(
                    ImplementationAttempt.checkpoint_id == context.checkpoint_id
                )
            )
            if attempt is None:
                raise StageExecutionFailure("IMPLEMENTATION_BINDING_MISSING", retryable=False)
            run = await session.get(AgentRun, context.run_id)
            preparation = await session.get(IssuePreparation, attempt.preparation_id)
            repository = await session.get(Repository, attempt.repository_id)
            artifact = await session.get(PlanningArtifactRecord, attempt.planning_artifact_id)
        if run is None or preparation is None or repository is None or artifact is None:
            raise StageExecutionFailure("IMPLEMENTATION_BINDING_MISSING", retryable=False)
        if (
            attempt.run_version != context.run_version
            or attempt.run_id != run.id
            or attempt.repository_id != repository.id
            or attempt.preparation_id != preparation.id
            or artifact.run_id != run.id
            or artifact.base_sha != preparation.base_sha
            or artifact.repository_id != repository.id
            or run.repository_id != repository.id
        ):
            raise StageExecutionFailure("IMPLEMENTATION_BINDING_STALE", retryable=False)
        parsed_artifact = PlanningArtifact.model_validate(artifact.artifact_json)
        if (
            parsed_artifact.run_id != run.id
            or parsed_artifact.repository_id != repository.id
            or parsed_artifact.base_sha != preparation.base_sha
            or parsed_artifact.artifact_digest != artifact.artifact_digest
            or canonical_digest(
                parsed_artifact.model_dump(mode="json", exclude={"artifact_digest"})
            )
            != artifact.artifact_digest
            or canonical_digest(parsed_artifact.proposal) != attempt.proposal_digest
        ):
            raise StageExecutionFailure("IMPLEMENTATION_ARTIFACT_INVALID", retryable=False)
        if attempt.status != "PENDING":
            # Never reapply a partly executed workspace after an ambiguous delivery. The
            # orchestrator appends a bounded retry attempt/session and retains prior evidence.
            raise StageExecutionFailure("IMPLEMENTATION_RECONCILIATION_REQUIRED", retryable=True)

        github = GitHubConnectionService(self.settings, self.database)
        client = SandboxControlClient(self.control_url, self.control_token)
        identity: SandboxExecutionIdentity | None = None
        sink = DatabaseExecutionSink(
            self.database,
            run_id=context.run_id,
            checkpoint_id=context.checkpoint_id,
            execution_id=context.execution_id,
            run_version=context.run_version,
            event_payload_max_bytes=self.settings.event_payload_max_bytes,
            publisher=self.publisher,
        )
        try:
            authorized = await github.authorize_repository_for_user(run.user_id, repository.id)
            target = PreparedRepositoryTarget.from_records(preparation, authorized.repository)
            source = GitHubRepositorySnapshotSource(github.client, authorized.access_token, target)
            archive = await _build_source_archive(source, target.base_sha)
            source_digest = hashlib.sha256(archive).hexdigest()
            await sink.bind_source(source_archive_digest=source_digest)
            identity = SandboxExecutionIdentity(
                session_id=attempt.sandbox_session_id,
                run_id=run.id,
                repository_id=repository.id,
                preparation_id=preparation.id,
                base_branch=preparation.base_branch,
                base_sha=preparation.base_sha,
                source_archive_sha256=source_digest,
            )
            await client.create(identity, archive)
            proposal = parsed_artifact.proposal
            envelope: dict[str, object] = {
                "schema_version": 1,
                "identity": {
                    "session_id": str(identity.session_id),
                    "run_id": str(identity.run_id),
                    "repository_id": str(identity.repository_id),
                    "preparation_id": str(identity.preparation_id),
                    "base_sha": identity.base_sha,
                },
                "planning_artifact_id": str(artifact.id),
                "proposal_digest": attempt.proposal_digest,
                "operations": [
                    {
                        "kind": operation.operation.value,
                        "path": operation.path,
                        "base_blob_sha": operation.base_blob_sha,
                        "replacement": operation.replacement_content,
                    }
                    for operation in proposal.operations
                ],
            }
            await client.apply_proposal(identity, envelope)
            await sink.mark_proposal_applied()
            discovery = await client.discover(identity)
            await sink.record_discovery(discovery.model_dump(mode="json"))
            for command_sequence, command in enumerate(discovery.commands, start=1):
                command_id = await sink.start_command(
                    sequence=command_sequence,
                    kind=command.kind.value,
                    classification=command.classification.value,
                    package_manager=discovery.package_manager.value,
                    argv=list(command.argv),
                    cwd=command.cwd,
                )
                final: SandboxCommandFinal | None = None
                async for message in client.execute(
                    identity,
                    command,
                    allow_elevated_install=(
                        self.settings.sandbox_allow_dependency_install
                        and command.kind.value == "INSTALL"
                    ),
                ):
                    if isinstance(message, SandboxOutputChunk):
                        await sink.record_output(
                            command_id=command_id,
                            command_sequence=command_sequence,
                            chunk_sequence=message.sequence,
                            stream=message.stream,
                            content=client.decode_chunk(message),
                        )
                    else:
                        final = message
                if final is None:
                    raise SandboxControlError("SANDBOX_STREAM_INCOMPLETE")
                await sink.complete_command(
                    command_id=command_id,
                    exit_code=final.exit_code,
                    duration_ms=final.duration_ms,
                    stdout_bytes=final.stdout_bytes,
                    stderr_bytes=final.stderr_bytes,
                    timed_out=final.timed_out,
                    output_truncated=final.output_truncated,
                    failure_code=final.failure_code,
                )
                if command.kind.value == "INSTALL" and final.failure_code is not None:
                    break
                if final.timed_out or final.output_truncated:
                    break
            return StageExecutionResult(
                next_state=None,
                detail_code="IMPLEMENTATION_EXECUTED",
                completion_action=CompleteImplementationAttempt(attempt.id),
            )
        except StaleImplementationWork:
            raise StageExecutionFailure("IMPLEMENTATION_STALE", retryable=True) from None
        except SandboxControlError:
            raise StageExecutionFailure("SANDBOX_CONTROL_UNAVAILABLE", retryable=True) from None
        except StageExecutionFailure:
            raise
        except Exception:
            raise StageExecutionFailure(
                "IMPLEMENTATION_EXECUTION_FAILED", retryable=False
            ) from None
        finally:
            cleanup_failed = False
            if identity is not None:
                try:
                    await client.cleanup(identity)
                except Exception:
                    cleanup_failed = True
            await client.close()
            await github.close()
            if cleanup_failed:
                raise StageExecutionFailure("SANDBOX_CLEANUP_FAILED", retryable=False)


async def _build_source_archive(
    source: GitHubRepositorySnapshotSource,
    base_sha: str,
) -> bytes:
    tree = await source.read_tree(base_sha)
    if tree.provider_truncated:
        raise ValueError("truncated repository trees cannot become execution workspaces")
    entries: list[tuple[str, int, bytes]] = []
    total_bytes = 0
    for entry in sorted(tree.entries, key=lambda value: value.path):
        if entry.object_type == "tree":
            continue
        if entry.object_type != "blob":
            raise ValueError("unsupported source object type")
        if entry.mode not in {"100644", "100755"}:
            raise ValueError("source links and special entries are unsupported")
        path = normalize_repository_path(entry.path)
        if len(entries) >= 20_000 or (
            entry.size_bytes is not None and entry.size_bytes > 8_388_608
        ):
            raise ValueError("source exceeds bounded file policy")
        content = await source.read_blob(entry)
        total_bytes += len(content)
        if len(content) > 8_388_608 or total_bytes > 134_217_728:
            raise ValueError("source exceeds bounded byte policy")
        blob_sha = hashlib.sha1(
            b"blob " + str(len(content)).encode("ascii") + b"\0" + content
        ).hexdigest()
        if blob_sha != entry.sha:
            raise ValueError("source blob digest mismatch")
        mode = 0o755 if entry.mode == "100755" else 0o644
        entries.append((path, mode, content))
    if not entries:
        raise ValueError("repository source is empty")
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode="w", format=tarfile.PAX_FORMAT) as archive:
        for path, mode, content in entries:
            info = tarfile.TarInfo(path)
            info.size = len(content)
            info.mode = mode
            info.mtime = 0
            info.uid = 0
            info.gid = 0
            info.uname = "root"
            info.gname = "root"
            archive.addfile(info, io.BytesIO(content))
    value = output.getvalue()
    if len(value) > 134_217_728:
        raise ValueError("source archive exceeds hard byte policy")
    return value
