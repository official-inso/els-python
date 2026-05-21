"""Core data types for the ELS Python SDK.

``ErrorEntry`` uses ``__slots__`` to keep per-entry memory low — important when
a busy service captures thousands of events. ``Level`` is a small typed helper
around the string severities the ELS API accepts.
"""
from __future__ import annotations

from typing import Any, Dict, Mapping, Optional

__all__ = ["Level", "Source", "ErrorEntry"]


class Level:
    """Severity levels accepted by the ELS API (debug < … < critical)."""

    DEBUG = "debug"
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"

    _PRIORITY: Dict[str, int] = {
        DEBUG: 0,
        INFO: 1,
        WARNING: 2,
        ERROR: 3,
        CRITICAL: 4,
    }

    @classmethod
    def priority(cls, level: Optional[str]) -> int:
        """Numeric ordering of a level; unknown/empty levels return ``-1``."""
        if level is None:
            return -1
        return cls._PRIORITY.get(level, -1)

    @classmethod
    def is_valid(cls, level: Optional[str]) -> bool:
        """Whether ``level`` is one of the known ELS levels."""
        return level in cls._PRIORITY


class Source:
    """Origin of an entry."""

    CLIENT = "client"
    SERVER = "server"


# Map of snake_case attribute → camelCase wire key. Only keys that differ are
# listed; identical names (message, url, level, source, browser, referrer,
# language, timestamp, stack, fingerprint, meta) pass through unchanged.
_FIELD_MAP = {
    "trace_id": "traceId",
    "component_stack": "componentStack",
    "user_agent": "userAgent",
    "screen_size": "screenSize",
    "viewport_size": "viewportSize",
    "error_category": "errorCategory",
    "app_slug": "appSlug",
    "service_name": "serviceName",
    "deployment_env": "deploymentEnv",
    "app_version": "appVersion",
    "session_id": "sessionId",
    "http_status": "httpStatus",
    "duration_ms": "durationMs",
}


class ErrorEntry:
    """A single error/log entry sent to ELS.

    ``message`` is the only required field. The client fills sensible defaults
    (``timestamp``, ``session_id``, identity fields from the config) before
    sending, so most call sites only set ``message`` plus a ``level``.
    """

    __slots__ = (
        "message",
        "url",
        "timestamp",
        "stack",
        "component_stack",
        "user_agent",
        "language",
        "screen_size",
        "viewport_size",
        "referrer",
        "level",
        "source",
        "browser",
        "error_category",
        "app_slug",
        "service_name",
        "deployment_env",
        "app_version",
        "fingerprint",
        "session_id",
        "http_status",
        "duration_ms",
        "meta",
    )

    def __init__(
        self,
        message: str,
        *,
        url: Optional[str] = None,
        timestamp: Optional[str] = None,
        stack: Optional[str] = None,
        component_stack: Optional[str] = None,
        user_agent: Optional[str] = None,
        language: Optional[str] = None,
        screen_size: Optional[str] = None,
        viewport_size: Optional[str] = None,
        referrer: Optional[str] = None,
        level: Optional[str] = None,
        source: Optional[str] = None,
        browser: Optional[str] = None,
        error_category: Optional[str] = None,
        app_slug: Optional[str] = None,
        service_name: Optional[str] = None,
        deployment_env: Optional[str] = None,
        app_version: Optional[str] = None,
        fingerprint: Optional[str] = None,
        session_id: Optional[str] = None,
        http_status: Optional[int] = None,
        duration_ms: Optional[int] = None,
        meta: Optional[Mapping[str, Any]] = None,
    ) -> None:
        self.message = message
        self.url = url
        self.timestamp = timestamp
        self.stack = stack
        self.component_stack = component_stack
        self.user_agent = user_agent
        self.language = language
        self.screen_size = screen_size
        self.viewport_size = viewport_size
        self.referrer = referrer
        self.level = level
        self.source = source
        self.browser = browser
        self.error_category = error_category
        self.app_slug = app_slug
        self.service_name = service_name
        self.deployment_env = deployment_env
        self.app_version = app_version
        self.fingerprint = fingerprint
        self.session_id = session_id
        self.http_status = http_status
        self.duration_ms = duration_ms
        self.meta = dict(meta) if meta is not None else None

    def to_payload(self) -> Dict[str, Any]:
        """Serialize to the ELS wire format (camelCase keys, ``None`` omitted)."""
        out: Dict[str, Any] = {}
        for name in self.__slots__:
            value = getattr(self, name)
            if value is None:
                continue
            out[_FIELD_MAP.get(name, name)] = value
        return out

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        lvl = self.level or "error"
        return f"ErrorEntry(level={lvl!r}, message={self.message!r})"
