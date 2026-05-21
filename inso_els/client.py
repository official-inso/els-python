"""The ELS client: a non-blocking, zero-dependency error/log shipper.

Capture calls (:meth:`ELSClient.capture_error`, :meth:`capture_message`, the
level shortcuts) never block and never raise — they enqueue an entry and return.
A single background daemon thread batches entries and sends them; if the server
is unreachable the batch is persisted to a JSONL disk buffer and retried on the
next start. Call :meth:`close` (or rely on the ``atexit`` hook) to flush on
shutdown.
"""
from __future__ import annotations

import atexit
import json
import os
import queue
import random
import sys
import tempfile
import threading
import time
import traceback
import uuid
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Mapping, Optional

from .transport import Transport, TransportError
from .types import ErrorEntry, Level, Source

__all__ = ["ELSClient", "Stats"]

DEFAULT_ENDPOINT = "https://api.insoweb.ru/els"


def _resolve_endpoint() -> str:
    # Internal override via env ELS_ENDPOINT (tests / self-hosted only).
    return os.environ.get("ELS_ENDPOINT") or DEFAULT_ENDPOINT


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


class Stats:
    """Snapshot of client runtime metrics."""

    __slots__ = ("enqueued", "dropped", "sent", "failed", "sampled")

    def __init__(self) -> None:
        self.enqueued = 0
        self.dropped = 0
        self.sent = 0
        self.failed = 0
        self.sampled = 0

    def as_dict(self) -> Dict[str, int]:
        return {
            "enqueued": self.enqueued,
            "dropped": self.dropped,
            "sent": self.sent,
            "failed": self.failed,
            "sampled": self.sampled,
        }

    def __repr__(self) -> str:  # pragma: no cover - debug aid
        return f"Stats({self.as_dict()})"


class _Flush:
    __slots__ = ("event",)

    def __init__(self, event: threading.Event) -> None:
        self.event = event


_STOP = object()


class ELSClient:
    def __init__(
        self,
        api_key: str,
        app_slug: str,
        *,
        deployment_env: str = "DEV",
        service_name: Optional[str] = None,
        app_version: Optional[str] = None,
        batch_size: int = 50,
        flush_interval: float = 5.0,
        queue_capacity: int = 10_000,
        max_retries: int = 3,
        retry_base_delay: float = 1.0,
        timeout: float = 10.0,
        sample_rate: float = 1.0,
        min_level: Optional[str] = None,
        default_level: str = Level.ERROR,
        default_source: str = Source.SERVER,
        buffer_dir: Optional[str] = None,
        max_buffer_bytes: int = 100 * 1024 * 1024,
        auth_header: str = "bearer",
        before_send: Optional[Callable[[ErrorEntry], Optional[ErrorEntry]]] = None,
        on_error: Optional[Callable[[Exception], None]] = None,
        auto_start: bool = True,
    ) -> None:
        if not api_key:
            raise ValueError("api_key is required")
        if not app_slug:
            raise ValueError("app_slug is required")

        self._app_slug = app_slug
        self._deployment_env = deployment_env
        self._service_name = service_name
        self._app_version = app_version
        self._batch_size = max(1, batch_size)
        self._flush_interval = max(0.05, flush_interval)
        self._sample_rate = sample_rate if 0.0 < sample_rate <= 1.0 else 1.0
        self._min_level = min_level
        self._default_level = default_level or Level.ERROR
        self._default_source = default_source or Source.SERVER
        self._before_send = before_send
        self._on_error = on_error
        self._max_buffer_bytes = max_buffer_bytes
        self._buffer_path = os.path.join(
            buffer_dir or tempfile.gettempdir(), ".els-buffer.jsonl"
        )

        self._transport = Transport(
            _resolve_endpoint(),
            api_key,
            timeout=timeout,
            max_retries=max_retries,
            retry_base_delay=retry_base_delay,
            auth_header=auth_header,
        )

        self._queue: "queue.Queue[Any]" = queue.Queue(maxsize=max(1, queue_capacity))
        self._stop = threading.Event()
        self._closed = threading.Event()
        self._session_id = "els-" + uuid.uuid4().hex
        self._user: Optional[Dict[str, Any]] = None
        self._user_lock = threading.Lock()
        self._disk_lock = threading.Lock()
        self._stats = Stats()
        self._stats_lock = threading.Lock()
        self._last_drop_warn = 0.0

        self._worker = threading.Thread(
            target=self._run, name="els-worker", daemon=True
        )
        if auto_start:
            self._worker.start()

        atexit.register(self.close)

    # ── capture API (never blocks, never raises) ──────────────────────────

    def capture_message(
        self, message: str, level: Optional[str] = None, **fields: Any
    ) -> None:
        """Capture a text message at ``level`` (default config level)."""
        entry = self._build_entry(message=message, level=level, **fields)
        if entry is not None:
            self._enqueue(entry)

    def capture_error(
        self,
        exc: Optional[BaseException] = None,
        *,
        level: Optional[str] = None,
        message: Optional[str] = None,
        **fields: Any,
    ) -> None:
        """Capture an exception with an automatic stack trace.

        Call inside an ``except`` block with no argument to capture the active
        exception, or pass one explicitly.
        """
        if exc is None:
            exc = sys.exc_info()[1]
        if exc is None and message is None:
            return
        msg = message or (str(exc) if exc and str(exc) else type(exc).__name__ if exc else "error")
        stack = None
        if exc is not None:
            stack = "".join(
                traceback.format_exception(type(exc), exc, exc.__traceback__)
            )
        entry = self._build_entry(
            message=msg, level=level or self._default_level, stack=stack, **fields
        )
        if entry is not None:
            self._enqueue(entry)

    def capture(self, entry: ErrorEntry) -> None:
        """Enqueue a pre-built :class:`ErrorEntry`."""
        self._enqueue(entry)

    def debug(self, message: str, **fields: Any) -> None:
        self.capture_message(message, Level.DEBUG, **fields)

    def info(self, message: str, **fields: Any) -> None:
        self.capture_message(message, Level.INFO, **fields)

    def warning(self, message: str, **fields: Any) -> None:
        self.capture_message(message, Level.WARNING, **fields)

    def error(self, message: str, **fields: Any) -> None:
        self.capture_message(message, Level.ERROR, **fields)

    def critical(self, message: str, **fields: Any) -> None:
        self.capture_message(message, Level.CRITICAL, **fields)

    # ── synchronous send / health ─────────────────────────────────────────

    def send_sync(
        self,
        entry_or_message: Any,
        level: Optional[str] = None,
        **fields: Any,
    ) -> bool:
        """Send a single entry synchronously, waiting for server confirmation.

        Use for critical events where delivery must be guaranteed. Returns
        ``True`` on success, ``False`` on failure (never raises).
        """
        if isinstance(entry_or_message, ErrorEntry):
            entry = entry_or_message
        else:
            built = self._build_entry(
                message=str(entry_or_message), level=level, **fields
            )
            if built is None:
                return False
            entry = built
        self._enrich(entry)
        if self._before_send is not None:
            try:
                result = self._before_send(entry)
            except Exception as exc:  # never let a hook break a send
                self._notify(exc)
                result = entry
            if result is None:
                return False
            entry = result
        if not self._passes_min_level(entry):
            return False
        try:
            self._transport.send_single(entry)
            self._bump("sent", 1)
            return True
        except TransportError as exc:
            self._bump("failed", 1)
            self._notify(exc)
            return False

    def health(self) -> bool:
        """Return ``True`` if the ELS server is reachable."""
        try:
            self._transport.health()
            return True
        except TransportError:
            return False

    # ── user context ──────────────────────────────────────────────────────

    def set_user(
        self,
        id: Optional[str] = None,
        *,
        email: Optional[str] = None,
        name: Optional[str] = None,
        **extra: Any,
    ) -> None:
        """Attach user info to all subsequent entries (as ``user.*`` meta)."""
        with self._user_lock:
            self._user = {"id": id, "email": email, "name": name, "extra": extra}

    def clear_user(self) -> None:
        with self._user_lock:
            self._user = None

    # ── stats / lifecycle ──────────────────────────────────────────────────

    def get_stats(self) -> Stats:
        with self._stats_lock:
            snap = Stats()
            snap.enqueued = self._stats.enqueued
            snap.dropped = self._stats.dropped
            snap.sent = self._stats.sent
            snap.failed = self._stats.failed
            snap.sampled = self._stats.sampled
            return snap

    @property
    def session_id(self) -> str:
        return self._session_id

    def flush(self, timeout: Optional[float] = None) -> bool:
        """Block until all currently-queued entries are sent (or ``timeout``)."""
        if self._closed.is_set() or not self._worker.is_alive():
            return True
        event = threading.Event()
        try:
            self._queue.put(_Flush(event), timeout=1.0)
        except queue.Full:
            return False
        return event.wait(timeout)

    def close(self, timeout: float = 10.0) -> None:
        """Graceful shutdown: stop the worker, drain the queue, persist remainder."""
        if self._closed.is_set():
            return
        self._closed.set()
        self._stop.set()
        try:
            self._queue.put_nowait(_STOP)
        except queue.Full:
            # Drop one item to make room for the stop signal.
            try:
                self._queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait(_STOP)
            except queue.Full:
                pass
        if self._worker.is_alive():
            self._worker.join(timeout)

    def __enter__(self) -> "ELSClient":
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()

    # ── internals ──────────────────────────────────────────────────────────

    def _build_entry(
        self, message: str, level: Optional[str] = None, **fields: Any
    ) -> Optional[ErrorEntry]:
        try:
            return ErrorEntry(message=message, level=level, **fields)
        except TypeError as exc:
            self._notify(exc)
            return None

    def _enqueue(self, entry: ErrorEntry) -> None:
        if self._closed.is_set():
            return
        if not self._passes_min_level(entry):
            return
        # Sampling: critical entries always pass.
        if self._sample_rate < 1.0 and (entry.level or self._default_level) != Level.CRITICAL:
            if random.random() >= self._sample_rate:
                self._bump("sampled", 1)
                return

        self._enrich(entry)

        if self._before_send is not None:
            try:
                result = self._before_send(entry)
            except Exception as exc:
                self._notify(exc)
                result = entry
            if result is None:
                return
            entry = result

        try:
            self._queue.put_nowait(entry)
            self._bump("enqueued", 1)
        except queue.Full:
            # Drop oldest, enqueue newest (bounded memory under overload).
            self._bump("dropped", 1)
            self._warn_drop()
            try:
                self._queue.get_nowait()
            except queue.Empty:
                pass
            try:
                self._queue.put_nowait(entry)
                self._bump("enqueued", 1)
            except queue.Full:
                pass

    def _passes_min_level(self, entry: ErrorEntry) -> bool:
        if self._min_level is None:
            return True
        min_p = Level.priority(self._min_level)
        entry_p = Level.priority(entry.level or self._default_level)
        if min_p < 0 or entry_p < 0:
            return True
        return entry_p >= min_p

    def _enrich(self, entry: ErrorEntry) -> None:
        if entry.timestamp is None:
            entry.timestamp = _utc_now_iso()
        if entry.level is None:
            entry.level = self._default_level
        if entry.source is None:
            entry.source = self._default_source
        if entry.app_slug is None:
            entry.app_slug = self._app_slug
        if entry.deployment_env is None:
            entry.deployment_env = self._deployment_env
        if entry.service_name is None:
            entry.service_name = self._service_name
        if entry.app_version is None:
            entry.app_version = self._app_version
        if entry.session_id is None:
            entry.session_id = self._session_id
        # url is intentionally left as-is: server entries legitimately have none
        # (the ELS server accepts a missing url for source="server").
        self._attach_user(entry)

    def _attach_user(self, entry: ErrorEntry) -> None:
        with self._user_lock:
            user = self._user
        if not user:
            return
        meta = dict(entry.meta) if entry.meta else {}
        if user.get("id"):
            meta.setdefault("user.id", user["id"])
        if user.get("email"):
            meta.setdefault("user.email", user["email"])
        if user.get("name"):
            meta.setdefault("user.name", user["name"])
        for key, value in (user.get("extra") or {}).items():
            meta.setdefault(f"user.{key}", value)
        entry.meta = meta

    # ── worker thread ───────────────────────────────────────────────────────

    def _run(self) -> None:
        self._flush_disk_buffer()
        batch: List[ErrorEntry] = []
        deadline = time.monotonic() + self._flush_interval

        while True:
            timeout = max(0.0, deadline - time.monotonic())
            try:
                item = self._queue.get(timeout=timeout)
            except queue.Empty:
                item = None

            if isinstance(item, ErrorEntry):
                batch.append(item)
                if len(batch) >= self._batch_size:
                    self._send_or_buffer(batch)
                    batch = []
                    deadline = time.monotonic() + self._flush_interval
            elif isinstance(item, _Flush):
                if batch:
                    self._send_or_buffer(batch)
                    batch = []
                deadline = time.monotonic() + self._flush_interval
                item.event.set()
            elif item is _STOP:
                self._drain_into(batch)
                if batch:
                    self._send_or_buffer(batch)
                return
            else:  # timeout fired
                if batch:
                    self._send_or_buffer(batch)
                    batch = []
                deadline = time.monotonic() + self._flush_interval
                if self._stop.is_set() and self._queue.empty():
                    return

    def _drain_into(self, batch: List[ErrorEntry]) -> None:
        while True:
            try:
                item = self._queue.get_nowait()
            except queue.Empty:
                return
            if isinstance(item, ErrorEntry):
                batch.append(item)
                if len(batch) >= self._batch_size:
                    self._send_or_buffer(batch)
                    batch.clear()
            elif isinstance(item, _Flush):
                item.event.set()

    def _send_or_buffer(self, batch: List[ErrorEntry]) -> None:
        try:
            self._transport.send_batch(batch)
            self._bump("sent", len(batch))
        except TransportError as exc:
            self._bump("failed", len(batch))
            self._notify(exc)
            self._write_disk(batch)

    # ── disk buffer ──────────────────────────────────────────────────────────

    def _write_disk(self, batch: List[ErrorEntry]) -> None:
        with self._disk_lock:
            try:
                if (
                    os.path.exists(self._buffer_path)
                    and os.path.getsize(self._buffer_path) >= self._max_buffer_bytes
                ):
                    return  # buffer full — drop rather than grow unbounded
                with open(self._buffer_path, "a", encoding="utf-8") as fh:
                    for entry in batch:
                        fh.write(
                            json.dumps(entry.to_payload(), separators=(",", ":"), ensure_ascii=False)
                        )
                        fh.write("\n")
            except OSError as exc:
                self._notify(exc)

    def _flush_disk_buffer(self) -> None:
        with self._disk_lock:
            if not os.path.exists(self._buffer_path):
                return
            try:
                with open(self._buffer_path, "r", encoding="utf-8") as fh:
                    lines = fh.readlines()
                os.remove(self._buffer_path)
            except OSError as exc:
                self._notify(exc)
                return

        entries: List[ErrorEntry] = []
        for line in lines:
            line = line.strip()
            if not line:
                continue
            try:
                entries.append(_entry_from_payload(json.loads(line)))
            except (ValueError, TypeError):
                continue

        for start in range(0, len(entries), self._batch_size):
            chunk = entries[start : start + self._batch_size]
            try:
                self._transport.send_batch(chunk)
                self._bump("sent", len(chunk))
            except TransportError as exc:
                self._notify(exc)
                self._write_disk(entries[start:])  # re-buffer the remainder
                return

    # ── helpers ──────────────────────────────────────────────────────────────

    def _bump(self, field: str, amount: int) -> None:
        with self._stats_lock:
            setattr(self._stats, field, getattr(self._stats, field) + amount)

    def _warn_drop(self) -> None:
        if self._on_error is None:
            return
        now = time.monotonic()
        if now - self._last_drop_warn < 1.0:
            return
        self._last_drop_warn = now
        self._notify(RuntimeError("els: queue full, dropping oldest entries"))

    def _notify(self, exc: Exception) -> None:
        if self._on_error is None:
            return
        try:
            self._on_error(exc)
        except Exception:
            pass


_PAYLOAD_TO_FIELD = {
    "traceId": "trace_id",
    "componentStack": "component_stack",
    "userAgent": "user_agent",
    "screenSize": "screen_size",
    "viewportSize": "viewport_size",
    "errorCategory": "error_category",
    "appSlug": "app_slug",
    "serviceName": "service_name",
    "deploymentEnv": "deployment_env",
    "appVersion": "app_version",
    "sessionId": "session_id",
    "httpStatus": "http_status",
    "durationMs": "duration_ms",
}


def _entry_from_payload(payload: Mapping[str, Any]) -> ErrorEntry:
    """Rebuild an ErrorEntry from a wire payload (used when reading the disk buffer)."""
    kwargs: Dict[str, Any] = {}
    message = ""
    for key, value in payload.items():
        if key == "message":
            message = value
            continue
        if key == "traceId":
            continue  # server generates its own trace id
        field = _PAYLOAD_TO_FIELD.get(key, key)
        if field in ErrorEntry.__slots__:
            kwargs[field] = value
    return ErrorEntry(message=message, **kwargs)
