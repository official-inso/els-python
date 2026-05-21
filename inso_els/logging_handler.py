"""A :class:`logging.Handler` that forwards standard-library log records to ELS.

Drop it onto any logger and existing ``logging`` calls report to ELS with no
call-site changes::

    import logging
    from inso_els import ELSClient, ELSHandler

    client = ELSClient(api_key="els_live_…", app_slug="api")
    logging.getLogger().addHandler(ELSHandler(client))
    logging.error("checkout failed")            # → ELS level "error"

Records logged with ``exc_info`` (e.g. ``logger.exception(...)``) carry a full
stack trace, just like :meth:`ELSClient.capture_error`.
"""
from __future__ import annotations

import logging
import traceback
from typing import Optional

from .client import ELSClient
from .types import Level

__all__ = ["ELSHandler"]

# Standard logging levels → ELS levels.
_LEVEL_MAP = {
    logging.CRITICAL: Level.CRITICAL,
    logging.ERROR: Level.ERROR,
    logging.WARNING: Level.WARNING,
    logging.INFO: Level.INFO,
    logging.DEBUG: Level.DEBUG,
    logging.NOTSET: Level.DEBUG,
}

# Attributes present on every LogRecord — everything else is user-supplied and
# goes into meta.
_RESERVED = set(
    vars(logging.makeLogRecord({})).keys()
) | {"message", "asctime", "taskName"}


def _map_level(levelno: int) -> str:
    if levelno >= logging.CRITICAL:
        return Level.CRITICAL
    if levelno >= logging.ERROR:
        return Level.ERROR
    if levelno >= logging.WARNING:
        return Level.WARNING
    if levelno >= logging.INFO:
        return Level.INFO
    return Level.DEBUG


class ELSHandler(logging.Handler):
    def __init__(self, client: ELSClient, level: int = logging.NOTSET) -> None:
        super().__init__(level)
        self._client = client

    def emit(self, record: logging.LogRecord) -> None:
        try:
            els_level = _map_level(record.levelno)
            message = record.getMessage()

            stack: Optional[str] = None
            if record.exc_info:
                stack = "".join(traceback.format_exception(*record.exc_info))
            elif record.stack_info:
                stack = record.stack_info

            meta = {
                key: value
                for key, value in record.__dict__.items()
                if key not in _RESERVED and not key.startswith("_")
            }
            meta.setdefault("logger", record.name)

            self._client.capture_message(
                message,
                els_level,
                stack=stack,
                url=getattr(record, "url", None) or record.name,
                meta=meta or None,
            )
        except Exception:  # logging handlers must never raise
            self.handleError(record)
