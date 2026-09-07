import uuid

import pytest
from pydantic import ValidationError

from app.domain.run_lifecycle import (
    AUTOMATIC_RETRY_STATES,
    CANCELLABLE_STATES,
    TERMINAL_STATES,
    TRANSITION_RULES,
    AgentRunState,
    IllegalRunTransition,
    TransitionOwner,
    TransitionRule,
    transition_rule,
)
from app.events.contracts import (
    RunCreatedPayload,
    event_id_for_sse,
    event_id_from_sse,
    validate_event_payload,
)
from app.queueing.contracts import SyntheticRunJobPayload


def test_frozen_state_machine_accepts_representative_system_and_user_edges() -> None:
    assert transition_rule(AgentRunState.CREATED, AgentRunState.ANALYZING).owner is (
        TransitionOwner.SYSTEM
    )


def test_transition_set_exactly_matches_frozen_architecture() -> None:
    expected = {
        ("CREATED", "ANALYZING"),
        ("ANALYZING", "PLANNING"),
        ("PLANNING", "IMPLEMENTING"),
        ("IMPLEMENTING", "VERIFYING"),
        ("VERIFYING", "PREPARING_REVIEW"),
        ("VERIFYING", "REPAIRING"),
        ("REPAIRING", "VERIFYING"),
        ("PREPARING_REVIEW", "WAITING_APPROVAL"),
        ("WAITING_APPROVAL", "PLANNING"),
        ("WAITING_APPROVAL", "REJECTED"),
        ("WAITING_APPROVAL", "PR_CREATING"),
        ("PR_CREATING", "COMPLETED"),
        ("PR_CREATING", "BLOCKED_STALE_BASE"),
        *((state.value, "CANCELLED") for state in CANCELLABLE_STATES),
        *((state.value, "FAILED") for state in AUTOMATIC_RETRY_STATES),
    }
    assert {(rule.source.value, rule.target.value) for rule in TRANSITION_RULES} == expected
    assert transition_rule(AgentRunState.VERIFYING, AgentRunState.REPAIRING).owner is (
        TransitionOwner.SYSTEM
    )
    assert transition_rule(AgentRunState.WAITING_APPROVAL, AgentRunState.REJECTED).owner is (
        TransitionOwner.USER
    )
    assert transition_rule(AgentRunState.CREATED, AgentRunState.CANCELLED).owner is (
        TransitionOwner.USER
    )


def _rule_sort_key(rule: TransitionRule) -> tuple[str, str]:
    return rule.source.value, rule.target.value


_SORTED_TRANSITION_RULES: list[TransitionRule] = list(TRANSITION_RULES)
_SORTED_TRANSITION_RULES.sort(key=_rule_sort_key)


@pytest.mark.parametrize("rule", _SORTED_TRANSITION_RULES)
def test_every_documented_transition_is_accepted(rule: TransitionRule) -> None:
    assert transition_rule(rule.source, rule.target) == rule


@pytest.mark.parametrize("terminal", sorted(TERMINAL_STATES, key=str))
def test_terminal_states_reject_every_transition(terminal: AgentRunState) -> None:
    with pytest.raises(IllegalRunTransition, match="terminal state"):
        transition_rule(terminal, AgentRunState.ANALYZING)


def test_illegal_shortcut_is_rejected() -> None:
    with pytest.raises(IllegalRunTransition, match="not allowed"):
        transition_rule(AgentRunState.CREATED, AgentRunState.COMPLETED)


def test_job_payload_is_strict_bounded_and_secret_free() -> None:
    payload = SyntheticRunJobPayload(
        job_id=uuid.uuid4(),
        run_id=uuid.uuid4(),
        stage=AgentRunState.ANALYZING,
        attempt=1,
        expected_version=1,
        request_id="request-123",
    )
    assert set(payload.model_dump()) == {
        "schema_version",
        "job_id",
        "run_id",
        "stage",
        "attempt",
        "expected_version",
        "request_id",
    }
    with pytest.raises(ValidationError):
        SyntheticRunJobPayload.model_validate({**payload.model_dump(), "credential": "unsafe"})


def test_event_payload_schema_and_size_limit_are_enforced() -> None:
    value = validate_event_payload(
        "run.created",
        RunCreatedPayload(kind="synthetic_infrastructure", state=AgentRunState.CREATED, version=1),
        max_bytes=1_024,
    )
    assert value == {"kind": "synthetic_infrastructure", "state": "CREATED", "version": 1}
    with pytest.raises(ValueError, match="byte limit"):
        validate_event_payload("run.created", value, max_bytes=1)
    with pytest.raises(ValueError, match="unsupported"):
        validate_event_payload("unsafe.event", value, max_bytes=1_024)


def test_sse_event_id_round_trip_rejects_unknown_format() -> None:
    event_id = uuid.uuid4()
    assert event_id_from_sse(event_id_for_sse(event_id)) == event_id
    with pytest.raises(ValueError, match="invalid"):
        event_id_from_sse("not-an-event-id")
