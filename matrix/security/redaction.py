"""Emit only fixed diagnostic codes. Never format an arbitrary exception or payload."""

import json
import logging
import sys
import threading
from enum import StrEnum
from typing import TextIO
from uuid import UUID


class Code(StrEnum):
    STARTED = "started"
    CHECKED = "diagnostics_completed"
    FAILED = "diagnostics_failed"
    CRASH = "unhandled_exception"
    STOPPED = "stopped"
    PROVIDER_FAILED = "provider_failed"
    STORAGE_FAILED = "assistant_storage_failed"
    ACTION_UNVERIFIED = "action_unverified"


class RedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        if not isinstance(record.msg, Code):
            record.msg = "[redacted]"
        record.args = ()
        record.exc_info = record.exc_text = record.stack_info = None
        return True


class SafeFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        correlation = getattr(record, "correlation_id", None)
        return json.dumps(
            {
                "time": self.formatTime(record),
                "event": str(record.msg),
                "correlation_id": str(correlation) if type(correlation) is UUID else None,
            }
        )


def diagnostic_logger(correlation_id: UUID, stream: TextIO | None = None) -> logging.LoggerAdapter:
    handler = logging.StreamHandler(stream)
    handler.addFilter(RedactionFilter())
    handler.setFormatter(SafeFormatter())
    # Isolate this sink from library loggers and any host application's handlers.
    logger = logging.Logger("matrix", logging.INFO)
    logger.propagate = False
    logger.addHandler(handler)
    return logging.LoggerAdapter(logger, {"correlation_id": correlation_id})


def install_exception_hooks(logger: logging.LoggerAdapter) -> None:
    # Network libraries can include untrusted response headers in debug logs.
    for name in ("httpx", "httpcore"):
        sink = logging.getLogger(name)
        sink.handlers[:] = [logging.NullHandler()]
        sink.propagate = False

    def report(*_args: object) -> None:
        logger.error(Code.CRASH)

    sys.excepthook = report
    threading.excepthook = report
    sys.unraisablehook = report
