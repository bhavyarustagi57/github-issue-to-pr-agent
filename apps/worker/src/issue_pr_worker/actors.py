import asyncio
import logging
import time
from collections.abc import Mapping
from typing import Any

import dramatiq
from pydantic import ValidationError

from app.analysis.state import (
    AnalysisJobMismatch,
    StaleAnalysisWork,
    checkpoint_index,
    claim_analysis_job,
    complete_analysis,
    fail_analysis,
)
from app.core.config import get_settings
from app.core.errors import APIError
from app.core.log_redaction import install_log_redaction
from app.core.observability import OperationalResult, emit_event
from app.db.session import Database
from app.domain.run_lifecycle import IllegalRunTransition
from app.domain.run_transitions import (
    JobContractMismatch,
    RunNotFound,
    StaleRunVersion,
    apply_synthetic_transition,
)
from app.events.publisher import OutboxPublisher
from app.github.service import GitHubConnectionService
from app.implementation.handler import ImplementationStageHandler
from app.models import AgentRun, IssuePreparation, Repository, RepositoryAnalysis
from app.orchestration.contracts import (
    OrchestrationJobPayload,
    StageExecutionFailure,
    StageHandler,
)
from app.orchestration.policy import RetryPolicy
from app.orchestration.state import (
    OrchestrationContractMismatch,
    OrchestrationPrerequisiteMissing,
    OrchestrationStateCorrupt,
    StaleOrchestrationWork,
    claim_orchestration_job,
    complete_orchestration_stage,
    fail_orchestration_stage,
    prepare_planning_job,
    wait_for_capability,
)
from app.planner.handler import PlannerStageHandler
from app.publication.handler import PublicationStageHandler
from app.queueing.broker import (
    ANALYSIS_QUEUE,
    ORCHESTRATION_QUEUE,
    SYNTHETIC_QUEUE,
    DramatiqJobQueue,
    broker_from_settings,
)
from app.queueing.contracts import (
    RepositoryAnalysisJobPayload,
    SyntheticRunJobPayload,
)
from app.redis_runtime import RedisRuntime
from app.repository_intelligence.context_contracts import PreparedIssueContext
from app.repository_intelligence.context_engine import IssueContextRetriever
from app.repository_intelligence.contracts import (
    PreparedRepositoryTarget,
    RepositoryIndex,
)
from app.repository_intelligence.github_source import GitHubRepositorySnapshotSource
from app.repository_intelligence.indexer import RepositoryIndexer
from app.review.handler import ReviewStageHandler
from app.review.state import prepare_review_job
from app.verification.handler import VerificationStageHandler
from app.verification.state import prepare_verification_job

install_log_redaction()
logger = logging.getLogger("issue_pr_worker")
settings = get_settings()
broker = broker_from_settings(settings)


async def process_synthetic_payload(payload: SyntheticRunJobPayload) -> None:
    database = Database.from_settings(settings)
    redis = RedisRuntime.from_settings(settings)
    publisher = OutboxPublisher(database, redis)
    try:
        async with database.session() as session:
            result = await apply_synthetic_transition(
                session,
                payload,
                event_payload_max_bytes=settings.event_payload_max_bytes,
            )
            await session.commit()
        await publisher.publish_pending_for_run(payload.run_id)
        logger.info(
            "synthetic infrastructure job reconciled",
            extra={
                "run_id": str(payload.run_id),
                "job_id": str(payload.job_id),
                "applied": result.applied,
                "version": result.version,
            },
        )
    finally:
        await redis.dispose()
        await database.dispose()


@dramatiq.actor(
    actor_name="process_synthetic_run",
    broker=broker,
    queue_name=SYNTHETIC_QUEUE,
    max_retries=3,
    min_backoff=250,
    max_backoff=2_000,
    time_limit=10_000,
)
def process_synthetic_run(raw_payload: dict[str, Any]) -> None:
    try:
        payload = SyntheticRunJobPayload.model_validate(raw_payload)
    except ValidationError:
        logger.error("synthetic infrastructure job rejected: invalid payload")
        return
    try:
        asyncio.run(process_synthetic_payload(payload))
    except (IllegalRunTransition, JobContractMismatch, RunNotFound, StaleRunVersion) as exc:
        # Deterministic contract/state failures must not be blindly retried.
        logger.error(
            "synthetic infrastructure job rejected",
            extra={
                "run_id": str(payload.run_id),
                "job_id": str(payload.job_id),
                "error_code": type(exc).__name__,
            },
        )


async def process_analysis_payload(payload: RepositoryAnalysisJobPayload) -> None:
    started = time.monotonic()
    database = Database.from_settings(settings)
    redis = RedisRuntime.from_settings(settings)
    publisher = OutboxPublisher(database, redis)
    github: GitHubConnectionService | None = None
    lease_owner = None
    analysis_version = payload.expected_analysis_version
    try:
        async with database.session() as session:
            claim = await claim_analysis_job(
                session,
                payload,
                lease_seconds=settings.analysis_lease_seconds,
                event_payload_max_bytes=settings.event_payload_max_bytes,
            )
            await session.commit()
        if not claim.applied or claim.lease_owner is None:
            emit_event(
                logger,
                logging.INFO,
                "worker.analysis.rejected",
                "worker.analysis",
                run_id=payload.run_id,
                job_id=payload.job_id,
                attempt=payload.attempt,
                result=OperationalResult.STALE,
                stale=True,
            )
            return
        lease_owner = claim.lease_owner
        analysis_version = claim.analysis_version
        await publisher.publish_pending_for_run(payload.run_id)

        async with database.session() as session:
            analysis = await session.get(RepositoryAnalysis, payload.analysis_id)
            if analysis is None:
                raise StaleAnalysisWork("analysis disappeared after claim")
            preparation = await session.get(IssuePreparation, analysis.preparation_id)
            repository = await session.get(Repository, analysis.repository_id)
            run = await session.get(AgentRun, payload.run_id)
            persisted_index = analysis.index_artifact
        if preparation is None or repository is None or run is None:
            raise AnalysisJobMismatch("prepared repository binding is incomplete")
        user_id = run.user_id

        github = GitHubConnectionService(settings, database)
        authorized = await github.authorize_repository_for_user(user_id, repository.id)
        target = PreparedRepositoryTarget.from_records(preparation, authorized.repository)

        async with asyncio.timeout(settings.analysis_timeout_seconds):
            if persisted_index is None:
                source = GitHubRepositorySnapshotSource(
                    github.client,
                    authorized.access_token,
                    target,
                )
                index = await RepositoryIndexer().index(target, source)
                async with database.session() as session:
                    analysis_version = await checkpoint_index(
                        session,
                        payload,
                        lease_owner,
                        analysis_version,
                        index,
                        event_payload_max_bytes=settings.event_payload_max_bytes,
                    )
                    await session.commit()
                await publisher.publish_pending_for_run(payload.run_id)
            else:
                index = RepositoryIndex.model_validate(persisted_index)

            issue = PreparedIssueContext.from_record(preparation)
            context = IssueContextRetriever().retrieve(issue, index)
            async with database.session() as session:
                analysis_version = await complete_analysis(
                    session,
                    payload,
                    lease_owner,
                    analysis_version,
                    index,
                    context,
                    event_payload_max_bytes=settings.event_payload_max_bytes,
                )
                await session.commit()
            await publisher.publish_pending_for_run(payload.run_id)
            try:
                async with database.session() as session:
                    dispatch = await prepare_planning_job(
                        session,
                        payload.run_id,
                        request_id=f"orch:{payload.run_id.hex}:1",
                        event_payload_max_bytes=settings.event_payload_max_bytes,
                    )
                    await session.commit()
                if dispatch.payload is not None:
                    DramatiqJobQueue(broker).enqueue_orchestration(dispatch.payload)
                await publisher.publish_pending_for_run(payload.run_id)
            except Exception:
                # Analysis is already canonical and complete. A durable pending checkpoint, when
                # created, can be redispatched through the recovery endpoint after transport loss.
                logger.error(
                    "planning orchestration dispatch remains pending recovery",
                    extra={"run_id": str(payload.run_id)},
                )
        logger.info(
            "repository analysis reconciled",
            extra={
                "run_id": str(payload.run_id),
                "job_id": str(payload.job_id),
                "attempt": payload.attempt,
                "analysis_version": analysis_version,
            },
        )
        emit_event(
            logger,
            logging.INFO,
            "worker.analysis.completed",
            "worker.analysis",
            run_id=payload.run_id,
            job_id=payload.job_id,
            attempt=payload.attempt,
            run_version=analysis_version,
            result=OperationalResult.SUCCEEDED,
            duration_ms=max(0, int((time.monotonic() - started) * 1000)),
        )
    except (AnalysisJobMismatch, StaleAnalysisWork):
        logger.info(
            "repository analysis stale or duplicate work rejected",
            extra={"run_id": str(payload.run_id), "job_id": str(payload.job_id)},
        )
        emit_event(
            logger,
            logging.INFO,
            "worker.analysis.rejected",
            "worker.analysis",
            run_id=payload.run_id,
            job_id=payload.job_id,
            attempt=payload.attempt,
            result=OperationalResult.STALE,
            stale=True,
            duration_ms=max(0, int((time.monotonic() - started) * 1000)),
        )
    except Exception as exc:
        error_code = (
            exc.code
            if isinstance(exc, APIError)
            else "ANALYSIS_TIMEOUT"
            if isinstance(exc, TimeoutError)
            else "ANALYSIS_EXECUTION_FAILED"
        )
        if lease_owner is not None:
            async with database.session() as session:
                changed = await fail_analysis(
                    session,
                    payload,
                    lease_owner,
                    analysis_version,
                    error_code=error_code,
                    event_payload_max_bytes=settings.event_payload_max_bytes,
                )
                await session.commit()
            if changed:
                await publisher.publish_pending_for_run(payload.run_id)
        logger.error(
            "repository analysis failed safely",
            extra={
                "run_id": str(payload.run_id),
                "job_id": str(payload.job_id),
                "error_code": error_code,
            },
        )
        emit_event(
            logger,
            logging.ERROR,
            "worker.analysis.failed",
            "worker.analysis",
            run_id=payload.run_id,
            job_id=payload.job_id,
            attempt=payload.attempt,
            result=OperationalResult.FAILED,
            error_code=error_code,
            duration_ms=max(0, int((time.monotonic() - started) * 1000)),
        )
    finally:
        if github is not None:
            await github.close()
        await redis.dispose()
        await database.dispose()


@dramatiq.actor(
    actor_name="process_repository_analysis",
    broker=broker,
    queue_name=ANALYSIS_QUEUE,
    max_retries=2,
    min_backoff=1_000,
    max_backoff=5_000,
    time_limit=160_000,
)
def process_repository_analysis(raw_payload: dict[str, Any]) -> None:
    try:
        payload = RepositoryAnalysisJobPayload.model_validate(raw_payload)
    except ValidationError:
        logger.error("repository analysis job rejected: invalid payload")
        return
    asyncio.run(process_analysis_payload(payload))


async def process_orchestration_payload(
    payload: OrchestrationJobPayload,
    handlers: Mapping[str, StageHandler] | None = None,
) -> None:
    started = time.monotonic()
    database = Database.from_settings(settings)
    redis = RedisRuntime.from_settings(settings)
    publisher = OutboxPublisher(database, redis)
    queue = DramatiqJobQueue(broker)
    lease_owner = None
    context = None
    try:
        async with database.session() as session:
            claim = await claim_orchestration_job(
                session,
                payload,
                lease_seconds=settings.orchestration_lease_seconds,
                event_payload_max_bytes=settings.event_payload_max_bytes,
            )
            await session.commit()
        if not claim.applied or claim.lease_owner is None or claim.context is None:
            emit_event(
                logger,
                logging.INFO,
                "worker.stage.rejected",
                "worker.orchestration",
                run_id=payload.run_id,
                job_id=payload.job_id,
                generation=payload.generation,
                attempt=payload.attempt,
                stage=payload.stage,
                result=OperationalResult.STALE,
                stale=True,
            )
            return
        lease_owner = claim.lease_owner
        context = claim.context
        emit_event(
            logger,
            logging.INFO,
            "worker.stage.started",
            "worker.orchestration",
            run_id=payload.run_id,
            job_id=payload.job_id,
            generation=payload.generation,
            attempt=payload.attempt,
            run_version=context.run_version,
            stage=payload.stage,
            result=OperationalResult.STARTED,
        )
        await publisher.publish_pending_for_run(payload.run_id)
        resolved_handlers: Mapping[str, StageHandler]
        if handlers is None:
            planner_handler = PlannerStageHandler(settings, database)
            configured_handlers: dict[str, StageHandler] = {
                planner_handler.capability_name: planner_handler,
                "review": ReviewStageHandler(settings, database),
                "publication": PublicationStageHandler(settings, database),
            }
            if settings.sandbox_execution_is_configured():
                implementation_handler = ImplementationStageHandler(settings, database, publisher)
                configured_handlers[implementation_handler.capability_name] = implementation_handler
                verification_handler = VerificationStageHandler(settings, database, publisher)
                configured_handlers[verification_handler.capability_name] = verification_handler
            resolved_handlers = configured_handlers
        else:
            resolved_handlers = handlers
        handler = resolved_handlers.get(claim.capability_name or "")
        if handler is None:
            async with database.session() as session:
                await wait_for_capability(
                    session,
                    payload,
                    lease_owner,
                    context.run_version,
                    event_payload_max_bytes=settings.event_payload_max_bytes,
                )
                await session.commit()
            await publisher.publish_pending_for_run(payload.run_id)
            emit_event(
                logger,
                logging.WARNING,
                "worker.stage.capability_unavailable",
                "worker.orchestration",
                run_id=payload.run_id,
                job_id=payload.job_id,
                generation=payload.generation,
                attempt=payload.attempt,
                stage=payload.stage,
                run_version=context.run_version,
                result=OperationalResult.FAILED,
                error_code="CAPABILITY_NOT_CONFIGURED",
                duration_ms=max(0, int((time.monotonic() - started) * 1000)),
            )
            return
        try:
            async with asyncio.timeout(settings.orchestration_stage_timeout_seconds):
                result = await handler.execute(context)
        except StageExecutionFailure as failure:
            raise failure
        except TimeoutError:
            raise StageExecutionFailure("ORCHESTRATION_TIMEOUT", retryable=True) from None
        except Exception:
            raise StageExecutionFailure("ORCHESTRATION_HANDLER_FAILED", retryable=False) from None
        async with database.session() as session:
            await complete_orchestration_stage(
                session,
                payload,
                lease_owner,
                context.run_version,
                result,
                event_payload_max_bytes=settings.event_payload_max_bytes,
            )
            followup = None
            if result.detail_code == "VERIFICATION_PASSED":
                followup = await prepare_review_job(
                    session,
                    payload.run_id,
                    request_id=f"review:{payload.run_id.hex}:{payload.generation + 1}",
                    event_payload_max_bytes=settings.event_payload_max_bytes,
                )
            if result.detail_code in {
                "IMPLEMENTATION_EXECUTED",
                "VERIFICATION_REPAIRABLE",
                "REPAIR_APPLIED",
            }:
                followup = await prepare_verification_job(
                    session,
                    payload.run_id,
                    request_id=f"verify:{payload.run_id.hex}:{payload.generation + 1}",
                    event_payload_max_bytes=settings.event_payload_max_bytes,
                )
            await session.commit()
        if followup is not None and followup.payload is not None:
            queue.enqueue_orchestration(followup.payload)
        await publisher.publish_pending_for_run(payload.run_id)
        emit_event(
            logger,
            logging.INFO,
            "worker.stage.completed",
            "worker.orchestration",
            run_id=payload.run_id,
            job_id=payload.job_id,
            generation=payload.generation,
            attempt=payload.attempt,
            run_version=context.run_version,
            stage=payload.stage,
            result=OperationalResult.SUCCEEDED,
            duration_ms=max(0, int((time.monotonic() - started) * 1000)),
        )
    except StageExecutionFailure as failure:
        if lease_owner is None or context is None:
            return
        try:
            async with database.session() as session:
                outcome = await fail_orchestration_stage(
                    session,
                    payload,
                    lease_owner,
                    context.run_version,
                    failure,
                    retry_policy=RetryPolicy(settings.orchestration_max_attempts),
                    request_id=(
                        f"orch:{payload.run_id.hex}:{payload.generation}:{payload.attempt + 1}"
                    ),
                    event_payload_max_bytes=settings.event_payload_max_bytes,
                )
                await session.commit()
        except StaleOrchestrationWork:
            # Cancellation/recovery may fence a handler while it terminates its sandbox.
            # Its late failure must not overwrite the newer canonical outcome.
            return
        if outcome.retry_payload is not None:
            queue.enqueue_orchestration(outcome.retry_payload)
        await publisher.publish_pending_for_run(payload.run_id)
        emit_event(
            logger,
            logging.WARNING if failure.retryable else logging.ERROR,
            "worker.stage.failed",
            "worker.orchestration",
            run_id=payload.run_id,
            job_id=payload.job_id,
            generation=payload.generation,
            attempt=payload.attempt,
            run_version=context.run_version,
            stage=payload.stage,
            result=OperationalResult.FAILED,
            error_code=failure.code,
            retryable=failure.retryable,
            duration_ms=max(0, int((time.monotonic() - started) * 1000)),
        )
    except (
        OrchestrationContractMismatch,
        OrchestrationPrerequisiteMissing,
        OrchestrationStateCorrupt,
        StaleOrchestrationWork,
    ):
        logger.info(
            "orchestration stale, duplicate, or inconsistent work rejected",
            extra={"run_id": str(payload.run_id), "job_id": str(payload.job_id)},
        )
        emit_event(
            logger,
            logging.INFO,
            "worker.stage.rejected",
            "worker.orchestration",
            run_id=payload.run_id,
            job_id=payload.job_id,
            generation=payload.generation,
            attempt=payload.attempt,
            stage=payload.stage,
            result=OperationalResult.STALE,
            stale=True,
            duration_ms=max(0, int((time.monotonic() - started) * 1000)),
        )
    finally:
        await redis.dispose()
        await database.dispose()


@dramatiq.actor(
    actor_name="process_agent_orchestration",
    broker=broker,
    queue_name=ORCHESTRATION_QUEUE,
    max_retries=0,
    time_limit=130_000,
)
def process_agent_orchestration(raw_payload: dict[str, Any]) -> None:
    try:
        payload = OrchestrationJobPayload.model_validate(raw_payload)
    except ValidationError:
        logger.error("orchestration job rejected: invalid payload")
        return
    asyncio.run(process_orchestration_payload(payload))
