import logging

import pytest
from fastapi.testclient import TestClient

from app.core.config import AppEnvironment, Settings
from app.core.observability import OperationalResult, emit_event
from app.main import create_app
from tests.test_api_foundation import AvailableDatabase, AvailableRedis


def test_structured_event_has_required_fields_and_redacts_values(
    caplog: pytest.LogCaptureFixture,
) -> None:
    logger = logging.getLogger("app.tests.observability")
    with caplog.at_level(logging.INFO, logger=logger.name):
        emit_event(
            logger,
            logging.INFO,
            "provider.call.completed",
            "worker.planner",
            run_id="00000000-0000-0000-0000-000000000001",
            result=OperationalResult.SUCCEEDED,
            provider_request_id="Bearer highly-sensitive-value",
            latency_ms=12,
            total_tokens=34,
        )

    record = caplog.records[-1]
    assert str(getattr(record, "timestamp")).endswith("+00:00")
    assert getattr(record, "severity") == "INFO"
    assert getattr(record, "component") == "worker.planner"
    assert getattr(record, "event") == "provider.call.completed"
    assert getattr(record, "run_id") == "00000000-0000-0000-0000-000000000001"
    assert getattr(record, "latency_ms") == 12
    assert getattr(record, "total_tokens") == 34
    assert "highly-sensitive-value" not in str(getattr(record, "provider_request_id"))


def test_structured_event_drops_unbounded_unknown_fields_without_affecting_workflow() -> None:
    emitted = emit_event(
        logging.getLogger(__name__), logging.INFO, "run.started", "worker.run", prompt="x"
    )

    assert emitted is False


def test_structured_event_does_not_propagate_logging_sink_failure() -> None:
    class BrokenHandler(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            raise RuntimeError("controlled logging sink failure")

    logger = logging.getLogger("app.tests.broken_observability")
    logger.propagate = False
    handler = BrokenHandler()
    logger.addHandler(handler)
    try:
        assert (
            emit_event(
                logger,
                logging.INFO,
                "run.started",
                "worker.run",
                result=OperationalResult.STARTED,
            )
            is False
        )
    finally:
        logger.removeHandler(handler)
        logger.propagate = True


def test_http_completion_log_uses_route_template_not_user_path(
    caplog: pytest.LogCaptureFixture,
) -> None:
    app = create_app(
        settings=Settings(app_env=AppEnvironment.TEST),
        database=AvailableDatabase(),
        redis=AvailableRedis(),
    )
    with caplog.at_level(logging.INFO, logger="app.core.request_id"):
        with TestClient(app) as client:
            response = client.get("/health", headers={"X-Request-ID": "operations-test"})

    assert response.status_code == 200
    completed = [
        record
        for record in caplog.records
        if getattr(record, "event", None) == "http.request.completed"
    ]
    assert len(completed) == 1
    assert getattr(completed[0], "request_id") == "operations-test"
    assert getattr(completed[0], "route") == "/health"
    assert getattr(completed[0], "status") == 200
    assert int(getattr(completed[0], "duration_ms")) >= 0


def test_diagnostics_fail_closed_when_authentication_is_unavailable() -> None:
    app = create_app(
        settings=Settings(app_env=AppEnvironment.TEST),
        database=AvailableDatabase(),
        redis=AvailableRedis(),
    )
    with TestClient(app) as client:
        response = client.get("/api/v1/runs/00000000-0000-0000-0000-000000000001/diagnostics")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "GITHUB_AUTH_UNAVAILABLE"
