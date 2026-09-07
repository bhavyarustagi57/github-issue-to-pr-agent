"""Conservative, bounded output ingestion. Never interpret terminal control sequences."""

import re

_CONTROL = re.compile(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|\][^\x07]*(?:\x07|$))|[\x00-\x08\x0b-\x1f\x7f]")
_SENSITIVE = re.compile(
    r"(?i)(?:\b(?:gh[pousr]_|github_pat_|sk-)[\w-]*|"
    r"(?:postgres(?:ql)?(?:\+asyncpg)?|rediss?)://\S*|"
    r"\b(?:authorization|proxy-authorization|cookie|set-cookie)\s*:.*|"
    r"-----BEGIN [^-]*PRIVATE KEY-----|\b[A-Za-z0-9+/=_-]{24,}\b|"
    r"[\"']\b[A-Z_][A-Z0-9_]*[\"']\s*:.*|\b(?:Bearer|Basic)\s+\S+|"
    r"[\"']?\b[A-Za-z_][\w.-]*[\"']?\s*=.*|"
    r"[\"']?\b[\w.-]*(?:secret|token|password|api_key|credential|session)[\w.-]*[\"']?\s*:.*)"
)


def safe_text(value: str, limit: int = 8192) -> str:
    """Redact detected credential/environment lines; no claim of universal secret detection."""
    # Redact before taking a display prefix so a limit cannot clip a secret marker.
    value = _CONTROL.sub("", value)
    return "\n".join(
        "[REDACTED sensitive line]" if _SENSITIVE.search(line) else line
        for line in value.split("\n")
    )[:limit]


def safe_output(value: str, *, continuation: bool = False) -> str:
    """Never publish an incomplete line, including a credential split across chunks.

    Fragment suppression avoids buffering plaintext between transactions. Raw byte counts and
    sequence identities are retained; the visible evidence explicitly identifies withheld text.
    A previous stream chunk's newline terminator is the only required continuation state.
    """
    lines = value.split("\n")
    if continuation and lines[0]:
        lines[0] = "[REDACTED continued line]"
    if lines[-1]:
        lines[-1] = "[REDACTED partial line]"
    return safe_text("\n".join(lines), 4096)


def safe_event_payload(name: str, payload: dict[str, object]) -> dict[str, object]:
    if name != "execution.output":
        return payload
    # Historical pre-redaction events have no reliable previous-stream boundary here.
    return {**payload, "content": safe_output(str(payload.get("content", "")), continuation=True)}
