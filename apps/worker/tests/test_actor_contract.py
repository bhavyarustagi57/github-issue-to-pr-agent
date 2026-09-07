import importlib

from pytest import MonkeyPatch

from app.core.config import get_settings
from app.queueing.broker import (
    ANALYSIS_ACTOR,
    ANALYSIS_QUEUE,
    ORCHESTRATION_ACTOR,
    ORCHESTRATION_QUEUE,
    SYNTHETIC_ACTOR,
    SYNTHETIC_QUEUE,
    _redis_broker,
)


def test_actor_has_bounded_retry_and_namespaced_queue(monkeypatch: MonkeyPatch) -> None:
    monkeypatch.setenv("APP_ENV", "test")
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:6379/15")
    get_settings.cache_clear()
    _redis_broker.cache_clear()
    module = importlib.import_module("issue_pr_worker.actors")
    actor = module.process_synthetic_run
    assert actor.actor_name == SYNTHETIC_ACTOR
    assert actor.queue_name == SYNTHETIC_QUEUE
    assert actor.options["max_retries"] == 3
    assert actor.options["time_limit"] == 10_000
    analysis_actor = module.process_repository_analysis
    assert analysis_actor.actor_name == ANALYSIS_ACTOR
    assert analysis_actor.queue_name == ANALYSIS_QUEUE
    assert analysis_actor.options["max_retries"] == 2
    assert analysis_actor.options["time_limit"] == 160_000
    orchestration_actor = module.process_agent_orchestration
    assert orchestration_actor.actor_name == ORCHESTRATION_ACTOR
    assert orchestration_actor.queue_name == ORCHESTRATION_QUEUE
    assert orchestration_actor.options["max_retries"] == 0
    assert orchestration_actor.options["time_limit"] == 130_000
