from dataclasses import dataclass
from enum import StrEnum


class AgentRunState(StrEnum):
    CREATED = "CREATED"
    ANALYZING = "ANALYZING"
    PLANNING = "PLANNING"
    IMPLEMENTING = "IMPLEMENTING"
    VERIFYING = "VERIFYING"
    REPAIRING = "REPAIRING"
    PREPARING_REVIEW = "PREPARING_REVIEW"
    WAITING_APPROVAL = "WAITING_APPROVAL"
    PR_CREATING = "PR_CREATING"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    CANCELLED = "CANCELLED"
    REJECTED = "REJECTED"
    BLOCKED_STALE_BASE = "BLOCKED_STALE_BASE"


class TransitionOwner(StrEnum):
    SYSTEM = "SYSTEM"
    USER = "USER"


@dataclass(frozen=True)
class TransitionRule:
    source: AgentRunState
    target: AgentRunState
    owner: TransitionOwner


_SYSTEM_EDGES = {
    (AgentRunState.CREATED, AgentRunState.ANALYZING),
    (AgentRunState.ANALYZING, AgentRunState.PLANNING),
    (AgentRunState.PLANNING, AgentRunState.IMPLEMENTING),
    (AgentRunState.IMPLEMENTING, AgentRunState.VERIFYING),
    (AgentRunState.VERIFYING, AgentRunState.PREPARING_REVIEW),
    (AgentRunState.VERIFYING, AgentRunState.REPAIRING),
    (AgentRunState.REPAIRING, AgentRunState.VERIFYING),
    (AgentRunState.PREPARING_REVIEW, AgentRunState.WAITING_APPROVAL),
    (AgentRunState.PR_CREATING, AgentRunState.COMPLETED),
    (AgentRunState.PR_CREATING, AgentRunState.BLOCKED_STALE_BASE),
}

_USER_EDGES = {
    (AgentRunState.WAITING_APPROVAL, AgentRunState.PLANNING),
    (AgentRunState.WAITING_APPROVAL, AgentRunState.REJECTED),
    (AgentRunState.WAITING_APPROVAL, AgentRunState.PR_CREATING),
}

_CANCELLABLE = {
    AgentRunState.CREATED,
    AgentRunState.ANALYZING,
    AgentRunState.PLANNING,
    AgentRunState.IMPLEMENTING,
    AgentRunState.VERIFYING,
    AgentRunState.REPAIRING,
    AgentRunState.PREPARING_REVIEW,
    AgentRunState.WAITING_APPROVAL,
    AgentRunState.PR_CREATING,
}

_FAILABLE = _CANCELLABLE - {AgentRunState.WAITING_APPROVAL} | {AgentRunState.PR_CREATING}

TERMINAL_STATES = frozenset(
    {
        AgentRunState.COMPLETED,
        AgentRunState.FAILED,
        AgentRunState.CANCELLED,
        AgentRunState.REJECTED,
        AgentRunState.BLOCKED_STALE_BASE,
    }
)
CANCELLABLE_STATES = frozenset(_CANCELLABLE)
AUTOMATIC_RETRY_STATES = frozenset(
    {
        AgentRunState.CREATED,
        AgentRunState.ANALYZING,
        AgentRunState.PLANNING,
        AgentRunState.IMPLEMENTING,
        AgentRunState.VERIFYING,
        AgentRunState.REPAIRING,
        AgentRunState.PREPARING_REVIEW,
        AgentRunState.PR_CREATING,
    }
)

TRANSITION_RULES: frozenset[TransitionRule] = frozenset(
    [TransitionRule(source, target, TransitionOwner.SYSTEM) for source, target in _SYSTEM_EDGES]
    + [TransitionRule(source, target, TransitionOwner.USER) for source, target in _USER_EDGES]
    + [
        TransitionRule(source, AgentRunState.CANCELLED, TransitionOwner.USER)
        for source in _CANCELLABLE
    ]
    + [TransitionRule(source, AgentRunState.FAILED, TransitionOwner.SYSTEM) for source in _FAILABLE]
)

_RULE_BY_EDGE = {(rule.source, rule.target): rule for rule in TRANSITION_RULES}


class IllegalRunTransition(ValueError):
    pass


def transition_rule(source: AgentRunState, target: AgentRunState) -> TransitionRule:
    if source in TERMINAL_STATES:
        raise IllegalRunTransition(f"terminal state {source.value} cannot transition")
    try:
        return _RULE_BY_EDGE[(source, target)]
    except KeyError as exc:
        raise IllegalRunTransition(
            f"transition {source.value} -> {target.value} is not allowed"
        ) from exc


def is_cancellable(state: AgentRunState) -> bool:
    return state in CANCELLABLE_STATES


def allows_automatic_retry(state: AgentRunState) -> bool:
    """Return lifecycle eligibility only; every concrete retry still needs its own bound."""
    return state in AUTOMATIC_RETRY_STATES
