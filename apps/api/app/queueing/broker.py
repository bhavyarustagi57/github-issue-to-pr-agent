from functools import lru_cache

import dramatiq
from dramatiq.brokers.redis import RedisBroker
from dramatiq.message import Message

from app.core.config import Settings
from app.queueing.contracts import (
    OrchestrationJobPayload,
    RepositoryAnalysisJobPayload,
    SyntheticRunJobPayload,
)

SYNTHETIC_QUEUE = "issue_to_pr.infrastructure"
SYNTHETIC_ACTOR = "process_synthetic_run"
ANALYSIS_QUEUE = "issue_to_pr.analysis"
ANALYSIS_ACTOR = "process_repository_analysis"
ORCHESTRATION_QUEUE = "issue_to_pr.orchestration"
ORCHESTRATION_ACTOR = "process_agent_orchestration"


@lru_cache(maxsize=4)
def _redis_broker(redis_url: str, namespace: str) -> RedisBroker:
    broker = RedisBroker(  # type: ignore[no-untyped-call]
        url=redis_url, namespace=f"{namespace}:dramatiq"
    )
    dramatiq.set_broker(broker)
    return broker


def broker_from_settings(settings: Settings) -> RedisBroker:
    return _redis_broker(settings.require_redis_url(), settings.redis_namespace)


class DramatiqJobQueue:
    def __init__(self, broker: RedisBroker) -> None:
        self.broker = broker

    @classmethod
    def from_settings(cls, settings: Settings) -> "DramatiqJobQueue":
        return cls(broker_from_settings(settings))

    def enqueue_synthetic(self, payload: SyntheticRunJobPayload) -> None:
        message: Message[None] = Message(
            queue_name=SYNTHETIC_QUEUE,
            actor_name=SYNTHETIC_ACTOR,
            args=(payload.model_dump(mode="json"),),
            kwargs={},
            options={},
        )
        self.broker.enqueue(message)  # type: ignore[no-untyped-call]

    def enqueue_analysis(self, payload: RepositoryAnalysisJobPayload) -> None:
        message: Message[None] = Message(
            queue_name=ANALYSIS_QUEUE,
            actor_name=ANALYSIS_ACTOR,
            args=(payload.model_dump(mode="json"),),
            kwargs={},
            options={},
        )
        self.broker.enqueue(message)  # type: ignore[no-untyped-call]

    def enqueue_orchestration(self, payload: OrchestrationJobPayload) -> None:
        message: Message[None] = Message(
            queue_name=ORCHESTRATION_QUEUE,
            actor_name=ORCHESTRATION_ACTOR,
            args=(payload.model_dump(mode="json"),),
            kwargs={},
            options={},
        )
        self.broker.enqueue(message)  # type: ignore[no-untyped-call]
