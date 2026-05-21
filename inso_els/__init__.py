"""Inso Error Logs Service (ELS) — Python SDK.

A non-blocking, zero-dependency client that captures, batches and ships errors
and structured logs to ELS. Only ``api_key`` and ``app_slug`` are required.

    from inso_els import ELSClient

    client = ELSClient(api_key="els_live_…", app_slug="api")
    try:
        risky()
    except Exception:
        client.capture_error()        # active exception + stack, non-blocking
    client.info("worker started")
    client.close()                    # flush on shutdown (also runs at exit)
"""
from .client import ELSClient, Stats
from .context import fields_from_headers, normalize_language
from .logging_handler import ELSHandler
from .transport import Transport, TransportError
from .types import ErrorEntry, Level, Source

__all__ = [
    "ELSClient",
    "Stats",
    "ErrorEntry",
    "Level",
    "Source",
    "ELSHandler",
    "Transport",
    "TransportError",
    "fields_from_headers",
    "normalize_language",
]

__version__ = "0.5.2"
