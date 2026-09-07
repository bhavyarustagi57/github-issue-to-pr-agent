"""Bounded structured operational events with an allowlisted, redacted field set."""

from __future__ import annotations

import logging
import re
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from enum import StrEnum

from app.implementation.redaction import safe_text

_EVENT = re.compile(r"^[a-z][a-z0-9_.]{2,99}$")
_COMPONENT = re.compile(r"^[a-z][a-z0-9_.-]{1,63}$")
_IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,254}$")
_FIELDS = {
    "request_id",
    "run_id",
    "repository_id",
    "job_id",
    "checkpoint_id",
    "attempt_id",
    "command_id",
    "sandbox_session_id",
    "publication_id",
    "provider_request_id",
    "provider_response_id",
    "generation",
    "attempt",
    "run_version",
    "event_sequence",
    "delivery_count",
    "method",
    "route",
    "stage",
    "state",
    "status",
    "result",
    "outcome",
    "error_code",
    "retryable",
    "stale",
    "duration_ms",
    "latency_ms",
    "input_tokens",
    "cached_input_tokens",
    "output_tokens",
    "reasoning_tokens",
    "total_tokens",
    "estimated_cost_usd",
    "cost_source",
    "published_count",
    "failure_code",
}


class OperationalResult(StrEnum):
    STARTED = "STARTED"
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    REJECTED = "REJECTED"
    STALE = "STALE"


def _safe_value(name: str, value: object) -> str | int | float | bool | None:
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, uuid.UUID):
        return str(value)
    if (name.endswith("_id") or name == "request_id") and isinstance(value, str):
        if _IDENTIFIER.fullmatch(value) is not None:
            return value
    rendered = safe_text(str(value), 255)
    if name == "route":
        return rendered[:160]
    return rendered


def emit_event(
    logger: logging.Logger,
    level: int,
    event: str,
    component: str,
    **fields: object,
) -> bool:
    """Emit one queryable event without allowing telemetry failure to alter workflow state."""
    if _EVENT.fullmatch(event) is None or _COMPONENT.fullmatch(component) is None:
        return False
    unknown = set(fields) - _FIELDS
    if unknown:
        return False
    extra: dict[str, object] = {
        "timestamp": datetime.now(UTC).isoformat(),
        "severity": logging.getLevelName(level),
        "component": component,
        "event": event,
    }
    extra.update({name: _safe_value(name, value) for name, value in fields.items()})
    try:
        logger.log(level, event, extra=extra)
    except Exception:
        # Telemetry is a projection. Invalid fields are dropped above, and a broken logging
        # sink must not become a second state-transition dependency.
        return False
    return True
