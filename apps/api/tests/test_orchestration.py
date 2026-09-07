import uuid

import pytest
from pydantic import ValidationError

from app.domain.run_lifecycle import AgentRunState
from app.events.contracts import OrchestrationEventPayload, validate_event_payload
from app.model_provider.errors import ProviderError, ProviderErrorCode
from app.orchestration.contracts import (
    OrchestrationCheckpointMetadata,
    OrchestrationJobPayload,
    StageExecutionFailure,
    StageExecutionResult,
)
from app.orchestration.policy import RetryDecision, RetryPolicy, provider_failure


def job_payload() -> OrchestrationJobPayload:
    return OrchestrationJobPayload(
        job_id=uuid.uuid4(),
        checkpoint_id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        stage=AgentRunState.PLANNING,
        generation=1,
        attempt=1,
        expected_run_version=2,
        request_id="orchestration-test",
    )


def test_orchestration_payload_is_strict_bounded_and_secret_free() -> None:
    payload = job_payload()
    assert set(payload.model_dump()) == {
        "schema_version",
        "job_id",
        "checkpoint_id",
        "run_id",
        "stage",
        "generation",
        "attempt",
        "expected_run_version",
        "request_id",
    }
    with pytest.raises(ValidationError):
        OrchestrationJobPayload.model_validate(
            {**payload.model_dump(), "authorization": "Bearer test-secret"}
        )
    with pytest.raises(ValidationError):
        OrchestrationJobPayload.model_validate(
            {**payload.model_dump(), "stage": AgentRunState.ANALYZING}
        )
    with pytest.raises(ValidationError):
        OrchestrationJobPayload.model_validate({**payload.model_dump(), "attempt": 6})


def test_checkpoint_metadata_accepts_only_safe_bounded_codes() -> None:
    value = OrchestrationCheckpointMetadata(
        capability="planner",
        detail_code="CAPABILITY_NOT_IMPLEMENTED",
    )
    assert value.model_dump() == {
        "schema_version": 1,
        "capability": "planner",
        "detail_code": "CAPABILITY_NOT_IMPLEMENTED",
    }
    with pytest.raises(ValidationError):
        OrchestrationCheckpointMetadata.model_validate(
            {
                "capability": "planner",
                "detail_code": "FAILED",
                "prompt": "test-secret-provider-body",
            }
        )


@pytest.mark.parametrize(
    ("attempt", "retryable", "expected"),
    [
        (1, True, RetryDecision.RETRY),
        (2, True, RetryDecision.RETRY),
        (3, True, RetryDecision.FAIL),
        (1, False, RetryDecision.FAIL),
    ],
)
def test_retry_policy_is_explicit_and_bounded(
    attempt: int, retryable: bool, expected: RetryDecision
) -> None:
    assert RetryPolicy(3).decide(attempt=attempt, retryable=retryable) is expected


def test_retry_policy_rejects_unbounded_or_invalid_configuration() -> None:
    with pytest.raises(ValueError):
        RetryPolicy(0)
    with pytest.raises(ValueError):
        RetryPolicy(6)
    with pytest.raises(ValueError):
        RetryPolicy(3).decide(attempt=0, retryable=True)


@pytest.mark.parametrize("code", list(ProviderErrorCode))
def test_provider_error_classification_maps_without_raw_provider_detail(
    code: ProviderErrorCode,
) -> None:
    provider_error = ProviderError(code, request_id="safe-request")
    failure = provider_failure(provider_error)
    assert failure.code == code.value
    assert failure.retryable is provider_error.retryable
    assert str(failure) == code.value
    assert "safe-request" not in str(failure)


def test_failure_and_success_contracts_reject_unbounded_detail() -> None:
    with pytest.raises(ValidationError):
        StageExecutionFailure("unsafe detail with spaces", retryable=False)
    with pytest.raises(ValidationError):
        StageExecutionResult(
            next_state=AgentRunState.IMPLEMENTING,
            detail_code="unsafe detail with spaces",
        )


def test_orchestration_event_is_strict_and_contains_no_private_payload() -> None:
    event = OrchestrationEventPayload(
        stage=AgentRunState.PLANNING,
        status="WAITING_CAPABILITY",
        generation=1,
        attempt=1,
        run_version=3,
        work_completed=False,
        retryable=False,
        capability="planner",
        detail_code="CAPABILITY_NOT_IMPLEMENTED",
    )
    payload = validate_event_payload(
        "orchestration.checkpointed",
        event,
        max_bytes=16_384,
    )
    rendered = str(payload)
    assert "CAPABILITY_NOT_IMPLEMENTED" in rendered
    assert "prompt" not in rendered
    assert "repository" not in rendered
    assert "secret" not in rendered
