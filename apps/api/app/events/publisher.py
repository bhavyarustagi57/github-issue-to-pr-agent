import logging
import time
import uuid
from datetime import UTC, datetime

from sqlalchemy import select

from app.core.observability import OperationalResult, emit_event
from app.db.session import Database
from app.models import EventOutbox, RunEvent
from app.redis_runtime import RedisRuntime


class EventPublicationUnavailable(RuntimeError):
    pass


logger = logging.getLogger(__name__)


class OutboxPublisher:
    def __init__(self, database: Database, redis: RedisRuntime) -> None:
        self.database = database
        self.redis = redis

    async def publish_event(self, event_id: uuid.UUID) -> bool:
        started = time.monotonic()
        async with self.database.session() as session:
            row = (
                await session.execute(
                    select(RunEvent, EventOutbox)
                    .join(EventOutbox, EventOutbox.event_id == RunEvent.id)
                    .where(RunEvent.id == event_id)
                )
            ).one_or_none()
            if row is None:
                raise LookupError("event outbox record does not exist")
            event, outbox = row
            if outbox.published_at is not None:
                return False

        try:
            await self.redis.publish_event_wakeup(event.run_id, event.id)
        except Exception as exc:
            async with self.database.session() as session:
                failed = await session.get(EventOutbox, event_id)
                if failed is not None and failed.published_at is None:
                    failed.publish_attempts += 1
                    failed.last_error_code = "REDIS_PUBLICATION_UNAVAILABLE"
                    await session.commit()
            emit_event(
                logger,
                logging.ERROR,
                "event.projection.failed",
                "api.outbox",
                run_id=event.run_id,
                event_sequence=event.sequence,
                result=OperationalResult.FAILED,
                error_code="REDIS_PUBLICATION_UNAVAILABLE",
                duration_ms=max(0, int((time.monotonic() - started) * 1000)),
            )
            raise EventPublicationUnavailable("Redis event publication is unavailable") from exc

        async with self.database.session() as session:
            published = await session.get(EventOutbox, event_id)
            if published is None:
                raise LookupError("event outbox record does not exist")
            if published.published_at is None:
                published.publish_attempts += 1
                published.published_at = datetime.now(UTC)
                published.last_error_code = None
                await session.commit()
                emit_event(
                    logger,
                    logging.INFO,
                    "event.projection.completed",
                    "api.outbox",
                    run_id=event.run_id,
                    event_sequence=event.sequence,
                    result=OperationalResult.SUCCEEDED,
                    duration_ms=max(0, int((time.monotonic() - started) * 1000)),
                )
                return True
        return False

    async def publish_pending_for_run(self, run_id: uuid.UUID, *, limit: int = 100) -> int:
        async with self.database.session() as session:
            event_ids = list(
                (
                    await session.scalars(
                        select(RunEvent.id)
                        .join(EventOutbox, EventOutbox.event_id == RunEvent.id)
                        .where(
                            RunEvent.run_id == run_id,
                            EventOutbox.published_at.is_(None),
                        )
                        .order_by(RunEvent.sequence)
                        .limit(limit)
                    )
                ).all()
            )
        count = 0
        for event_id in event_ids:
            if await self.publish_event(event_id):
                count += 1
        return count
