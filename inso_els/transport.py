"""HTTP transport for the ELS SDK — standard library only (no ``requests``).

A single :class:`Transport` instance is shared by the background worker and by
synchronous sends. Each request opens a short-lived connection so there are no
stale sockets across threads; batching keeps the connection count low. Retries
use exponential backoff and honour ``Retry-After`` on ``429``.
"""
from __future__ import annotations

import http.client
import json
import socket
import ssl
import time
import urllib.parse
from typing import Optional, Sequence

from .types import ErrorEntry

__all__ = ["Transport", "TransportError"]


class TransportError(Exception):
    """Raised internally when a request ultimately fails. Never escapes the SDK."""

    def __init__(self, message: str, status: int = 0, retryable: bool = True) -> None:
        super().__init__(message)
        self.status = status
        self.retryable = retryable


class Transport:
    def __init__(
        self,
        endpoint: str,
        api_key: str,
        *,
        timeout: float = 10.0,
        max_retries: int = 3,
        retry_base_delay: float = 1.0,
        auth_header: str = "bearer",
    ) -> None:
        parts = urllib.parse.urlsplit(endpoint)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ValueError(f"invalid ELS endpoint: {endpoint!r}")
        self._scheme = parts.scheme
        self._host = parts.hostname
        self._port = parts.port
        self._base_path = parts.path.rstrip("/")
        self._api_key = api_key
        self._timeout = timeout
        self._max_retries = max(0, max_retries)
        self._retry_base_delay = retry_base_delay
        self._auth_header = auth_header
        self._ssl_ctx = ssl.create_default_context() if parts.scheme == "https" else None

    # ── public API ────────────────────────────────────────────────────────

    def send_batch(self, entries: Sequence[ErrorEntry]) -> None:
        body = json.dumps(
            {"errors": [e.to_payload() for e in entries]},
            separators=(",", ":"),
            ensure_ascii=False,
        ).encode("utf-8")
        self._post("/errors/batch", body)

    def send_single(self, entry: ErrorEntry) -> None:
        body = json.dumps(
            entry.to_payload(), separators=(",", ":"), ensure_ascii=False
        ).encode("utf-8")
        self._post("/errors", body)

    def health(self) -> None:
        """GET /health; raises :class:`TransportError` if unreachable/non-2xx."""
        conn = self._new_connection()
        try:
            conn.request("GET", self._path("/health"), headers=self._headers())
            resp = conn.getresponse()
            resp.read()
            if resp.status >= 300:
                raise TransportError(
                    f"health check returned {resp.status}", status=resp.status
                )
        except (OSError, http.client.HTTPException) as exc:
            raise TransportError(f"health check failed: {exc}") from exc
        finally:
            conn.close()

    # ── internals ─────────────────────────────────────────────────────────

    def _path(self, suffix: str) -> str:
        return self._base_path + suffix

    def _headers(self) -> dict:
        headers = {"Content-Type": "application/json"}
        if self._auth_header == "bearer":
            headers["Authorization"] = f"Bearer {self._api_key}"
        else:
            headers["X-API-Key"] = self._api_key
        return headers

    def _new_connection(self) -> http.client.HTTPConnection:
        if self._scheme == "https":
            return http.client.HTTPSConnection(
                self._host, self._port, timeout=self._timeout, context=self._ssl_ctx
            )
        return http.client.HTTPConnection(
            self._host, self._port, timeout=self._timeout
        )

    def _post(self, suffix: str, body: bytes) -> None:
        path = self._path(suffix)
        last_error: Optional[TransportError] = None

        for attempt in range(self._max_retries + 1):
            if attempt > 0:
                delay = self._retry_base_delay * (2 ** (attempt - 1))
                time.sleep(delay)

            conn = self._new_connection()
            try:
                conn.request("POST", path, body=body, headers=self._headers())
                resp = conn.getresponse()
                payload = resp.read()
                status = resp.status

                if 200 <= status < 300:
                    return

                if status == 429 and attempt < self._max_retries:
                    retry_after = resp.getheader("Retry-After")
                    if retry_after and retry_after.isdigit():
                        time.sleep(int(retry_after))
                    last_error = TransportError(
                        f"rate limited: {payload[:200]!r}", status=429
                    )
                    continue

                if status >= 500:
                    last_error = TransportError(
                        f"server error {status}: {payload[:200]!r}", status=status
                    )
                    continue

                # 4xx (other than 429) — permanent, do not retry.
                raise TransportError(
                    f"request failed {status}: {payload[:500]!r}",
                    status=status,
                    retryable=False,
                )
            except (OSError, socket.timeout, http.client.HTTPException) as exc:
                last_error = TransportError(f"network error: {exc}")
            finally:
                conn.close()

        raise last_error or TransportError("request failed after retries")
