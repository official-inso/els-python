"""Helpers for deriving ELS entry fields from an incoming HTTP request."""
from __future__ import annotations

from typing import Any, Dict, Mapping, Optional

__all__ = ["fields_from_headers", "normalize_language"]


def normalize_language(value: str) -> str:
    """Reduce an ``Accept-Language`` header to its first tag, trimmed to 20 chars.

    A raw header like ``"ru-RU,ru;q=0.9,en-US;q=0.8"`` becomes ``"ru-RU"``. The
    ELS schema caps ``language`` at 20 characters; sending the raw header would
    get the whole entry rejected.
    """
    first = value.split(",", 1)[0].strip()
    return first[:20]


def fields_from_headers(
    headers: Mapping[str, str],
    url: Optional[str] = None,
) -> Dict[str, Any]:
    """Extract ELS context fields from request headers.

    Pulls ``user_agent`` (User-Agent), ``language`` (Accept-Language) and
    ``referrer`` (Referer) from a request's headers, plus an optional ``url``.
    Header lookup is case-insensitive, so it works with Flask, Django,
    FastAPI/Starlette ``request.headers`` and a plain ``dict``. Values are
    normalised to the ELS schema limits (language → first tag ≤ 20, userAgent
    ≤ 1000, referrer ≤ 2000) so a long header never gets the entry rejected.

    The result is meant to be splatted into :class:`~inso_els.ErrorEntry`:

    >>> from inso_els import ErrorEntry, fields_from_headers
    >>> entry = ErrorEntry(
    ...     message="checkout failed",
    ...     **fields_from_headers(request.headers, url=str(request.url)),
    ... )
    >>> client.capture(entry)

    :param headers: Mapping of HTTP header names to values (case-insensitive).
    :param url: Optional request URL or path to attach as ``url``.
    :returns: A dict with any of ``url``, ``user_agent``, ``language``,
        ``referrer`` that were present (empty values are omitted).
    """
    lower = {str(k).lower(): v for k, v in dict(headers).items()}
    out: Dict[str, Any] = {}
    if url:
        out["url"] = url
    user_agent = lower.get("user-agent")
    if user_agent:
        out["user_agent"] = user_agent[:1000]
    language = lower.get("accept-language")
    if language:
        out["language"] = normalize_language(language)
    referrer = lower.get("referer") or lower.get("referrer")
    if referrer:
        out["referrer"] = referrer[:2000]
    return out
