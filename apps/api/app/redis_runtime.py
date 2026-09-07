import asyncio
import json
import uuid
from typing import Any

from redis.asyncio import Redis
from redis.asyncio.client import PubSub

from app.core.config import Settings
from app.events.contracts import event_id_for_sse


class RedisRuntime:
    """Async Redis access for readiness and disposable event wakeups only."""

    def __init__(self, client: Redis | None, *, namespace: str, timeout_seconds: float) -> None:
        self.client = client
        self.namespace = namespace
        self.timeout_seconds = timeout_seconds

    @classmethod
    def from_settings(cls, settings: Settings) -> "RedisRuntime":
        client = None
        if settings.redis_url is not None:
            client = Redis.from_url(
                str(settings.redis_url),
                decode_responses=True,
                socket_connect_timeout=settings.redis_connect_timeout_seconds,
                socket_timeout=settings.redis_connect_timeout_seconds,
            )
        return cls(
            client,
            namespace=settings.redis_namespace,
            timeout_seconds=settings.redis_connect_timeout_seconds,
        )

    def run_channel(self, run_id: uuid.UUID) -> str:
        return f"{self.namespace}:run:{run_id}:events"

    async def ping(self) -> None:
        if self.client is None:
            raise RuntimeError("REDIS_URL is not configured")
        async with asyncio.timeout(self.timeout_seconds):
            await self.client.ping()

    async def publish_event_wakeup(self, run_id: uuid.UUID, event_id: uuid.UUID) -> None:
        if self.client is None:
            raise RuntimeError("REDIS_URL is not configured")
        message = json.dumps({"event_id": event_id_for_sse(event_id)}, separators=(",", ":"))
        async with asyncio.timeout(self.timeout_seconds):
            await self.client.publish(self.run_channel(run_id), message)

    async def subscribe_to_run(self, run_id: uuid.UUID) -> PubSub:
        if self.client is None:
            raise RuntimeError("REDIS_URL is not configured")
        pubsub = self.client.pubsub(ignore_subscribe_messages=True)
        await pubsub.subscribe(self.run_channel(run_id))
        return pubsub

    async def get_message(self, pubsub: PubSub, timeout: float) -> dict[str, Any] | None:
        result = await pubsub.get_message(timeout=timeout)
        return result if isinstance(result, dict) else None

    async def close_subscription(self, pubsub: PubSub) -> None:
        try:
            # Send an explicit UNSUBSCRIBE so Redis observes cleanup before the connection closes.
            # Relying on socket teardown alone made the real SSE gate timing-dependent on Windows.
            await pubsub.unsubscribe()
        finally:
            await pubsub.aclose()  # type: ignore[no-untyped-call]

    async def dispose(self) -> None:
        if self.client is not None:
            await self.client.aclose()
