import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.analysis import router as analysis_router
from app.api.events import router as event_router
from app.api.execution import router as execution_router
from app.api.github import router as github_router
from app.api.health import router as health_router
from app.api.operations import router as operations_router
from app.api.planner import router as planner_router
from app.api.publication import router as publication_router
from app.api.review import router as review_router
from app.api.synthetic import router as synthetic_router
from app.core.config import Settings, get_settings
from app.core.errors import install_error_handlers
from app.core.http_security import IngressSecurityMiddleware, RateLimiter
from app.core.log_redaction import install_log_redaction
from app.core.request_id import RequestIDMiddleware
from app.db.session import Database
from app.events.publisher import OutboxPublisher
from app.github.service import GitHubConnectionService
from app.queueing.broker import DramatiqJobQueue
from app.redis_runtime import RedisRuntime


def create_app(
    *,
    settings: Settings | None = None,
    database: Database | None = None,
    redis: RedisRuntime | None = None,
    job_queue: DramatiqJobQueue | None = None,
    outbox_publisher: OutboxPublisher | None = None,
    github_service: GitHubConnectionService | None = None,
) -> FastAPI:
    """Build the API with replaceable dependency boundaries for tests."""
    resolved_settings = settings or get_settings()
    install_log_redaction()
    resolved_database = database or Database.from_settings(resolved_settings)
    resolved_redis = redis or RedisRuntime.from_settings(resolved_settings)
    resolved_job_queue = job_queue
    if resolved_settings.redis_url is not None and resolved_job_queue is None:
        resolved_job_queue = DramatiqJobQueue.from_settings(resolved_settings)
    resolved_publisher = outbox_publisher or OutboxPublisher(resolved_database, resolved_redis)
    resolved_github_service = github_service
    if resolved_github_service is None and resolved_settings.github_is_configured():
        resolved_github_service = GitHubConnectionService(resolved_settings, resolved_database)
    logging.getLogger("app").setLevel(resolved_settings.log_level.value)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        try:
            yield
        finally:
            await resolved_database.dispose()
            await resolved_redis.dispose()
            if resolved_github_service is not None:
                await resolved_github_service.close()

    application = FastAPI(
        title=resolved_settings.app_name,
        version="0.3.0",
        lifespan=lifespan,
    )
    application.include_router(publication_router)
    application.state.settings = resolved_settings
    application.state.database = resolved_database
    application.state.redis = resolved_redis
    application.state.job_queue = resolved_job_queue
    application.state.outbox_publisher = resolved_publisher
    application.state.github_service = resolved_github_service
    application.state.rate_limiter = RateLimiter()
    application.add_middleware(IngressSecurityMiddleware, limiter=application.state.rate_limiter)
    allowed_origins = resolved_settings.allowed_web_origins()
    if allowed_origins:
        application.add_middleware(
            CORSMiddleware,
            allow_origins=allowed_origins,
            allow_credentials=True,
            allow_methods=["GET", "POST"],
            allow_headers=[
                "Content-Type",
                "Idempotency-Key",
                "If-Match",
                "Last-Event-ID",
                "X-Request-ID",
            ],
            expose_headers=["X-Request-ID", "Retry-After"],
        )
    application.add_middleware(
        RequestIDMiddleware,
        header_name=resolved_settings.request_id_header,
    )
    install_error_handlers(application)
    application.include_router(health_router)
    application.include_router(github_router)
    application.include_router(analysis_router)
    application.include_router(planner_router)
    application.include_router(review_router)
    application.include_router(event_router)
    application.include_router(execution_router)
    application.include_router(operations_router)
    if resolved_settings.enable_synthetic_pipeline:
        application.include_router(synthetic_router)
    return application


app = create_app()
