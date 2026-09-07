"""Redact formatted log messages before handlers; never retain raw exception tracebacks."""

import logging

from app.implementation.redaction import safe_text


def install_log_redaction() -> None:
    previous = logging.getLogRecordFactory()
    if getattr(previous, "security_redaction", False):
        return

    def factory(*args: object, **kwargs: object) -> logging.LogRecord:
        record = previous(*args, **kwargs)
        record.msg = safe_text(record.getMessage())
        record.args = ()
        if record.exc_info:
            record.msg += " [exception detail withheld]"
            record.exc_info = None
            record.exc_text = None
        record.stack_info = None
        return record

    factory.security_redaction = True  # type: ignore[attr-defined]
    logging.setLogRecordFactory(factory)
