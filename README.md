# ELS Python SDK

Zero-dependency Python SDK for the **Error Logs Service (ELS)** — a managed SaaS for centralised event logging (debug → fatal) with AI-assisted error triage. Non-blocking capture, background batching, retry, disk buffering, and a `logging` handler. Standard library only.

## What you get

ELS ships with a built-in admin dashboard. Every event captured by this SDK lands there with full-text search, faceted filtering, AI-assisted diagnosis, and version-aware regression detection.

| | |
|---|---|
| ![Logs list](https://raw.githubusercontent.com/official-inso/els-go/main/docs/screenshots/01-error-logs-list.png) | ![Event detail](https://raw.githubusercontent.com/official-inso/els-go/main/docs/screenshots/02-event-detail-info.png) |
| Virtual table with facet sidebar (app, env, **version**, source, level, browser, IP, category). Live mode auto-refreshes every 5s. | Full event metadata: timestamps, geo, env, **app version**, fingerprint, session, repetition cards, in-session correlation. |
| ![AI diagnosis](https://raw.githubusercontent.com/official-inso/els-go/main/docs/screenshots/03-error-detail-ai.png) | ![Analytics](https://raw.githubusercontent.com/official-inso/els-go/main/docs/screenshots/04-analytics-dashboard.png) |
| Parsed stack trace + AI-assisted diagnosis: what broke, where, how to fix. | Timeline, donuts, top URLs/IPs, hourly heatmap, **version-regression widget**. |

Don't have an API key yet? **[Sign up at lk.insoweb.ru](https://lk.insoweb.ru)** — takes under a minute.

## Install

```bash
pip install inso-els
```

No runtime dependencies. Python 3.8+.

## Quick Start

```python
import os
from inso_els import ELSClient

client = ELSClient(
    api_key=os.environ["ELS_API_KEY"],
    app_slug="my-service",
    deployment_env="PRODUCTION",
    app_version=os.environ.get("BUILD_VERSION"),  # see "Versioning" below
)

try:
    risky_operation()
except Exception:
    client.capture_error()            # active exception + stack, non-blocking

client.info("worker started")          # structured message
client.close()                          # flush on shutdown (also runs at exit)
```

`capture_error()` with no argument captures the exception currently being
handled. Pass one explicitly outside an `except` block:

```python
client.capture_error(exc, url="/api/orders", level="critical")
```

## Core Concepts

### Async vs Sync

Most captures are **async** — they return immediately and the entry is sent by a
background worker thread:

```python
client.capture_error(err, url="/api")     # non-blocking
client.capture_message("started", "info") # non-blocking
```

For critical events where you need **delivery confirmation**, use `send_sync`:

```python
ok = client.send_sync("payment failed", "critical", url="/api/pay")
if not ok:
    ...  # the entry was NOT delivered
```

### Enriching entries

Every capture accepts keyword fields that map to the entry:

```python
client.capture_error(
    err,
    url="/api/orders",
    level="critical",
    meta={"order_id": "123"},
    error_category="payment",
)
```

Build a full entry explicitly when you need to:

```python
from inso_els import ErrorEntry

client.capture(ErrorEntry(message="manual", level="warning", url="/x"))
```

### Level Shortcuts

Logger-style helpers for messages:

```python
client.debug("cache warm")
client.info("user logged in", meta={"user_id": 42})
client.warning("retry budget low")
client.error("validation failed")     # a *message* at error level
client.critical("disk full")
```

> `client.error(msg)` logs a message. To capture an exception **with a stack
> trace**, use `client.capture_error(exc)`.

### Request Context

Pull `user_agent`, `language` (first tag, ≤ 20 chars) and `referrer` from an
incoming request's headers — works with Flask, Django and FastAPI:

```python
from inso_els import fields_from_headers

client.capture_error(exc, **fields_from_headers(request.headers, url=str(request.url)))
```

## Features

### `logging` integration

Route the standard library `logging` to ELS with no call-site changes:

```python
import logging
from inso_els import ELSClient, ELSHandler

client = ELSClient(api_key="els_live_…", app_slug="api")
logging.getLogger().addHandler(ELSHandler(client))

logging.error("checkout failed")              # → ELS level "error"
logging.exception("unhandled")                # carries the full stack trace
```

Record attributes (the `extra={...}` dict) become entry `meta`.

### User Context

```python
client.set_user("usr_123", email="john@example.com", tenant="acme")
# All subsequent entries include user.id, user.email, user.tenant in meta
client.clear_user()
```

### Sampling

```python
ELSClient(..., sample_rate=0.1)   # send ~10% of non-critical entries
```

Critical-level entries always pass regardless of the sample rate.

### Level Filtering

```python
from inso_els import Level
ELSClient(..., min_level=Level.WARNING)   # drops debug and info
```

Priority: `debug` < `info` < `warning` < `error` < `critical`.

### Health Check

```python
if not client.health():
    print("ELS unreachable")
```

### Disk Buffering

When the server is unreachable after retries, the batch is appended to
`.els-buffer.jsonl` in `buffer_dir` (default: the system temp dir). On the next
start, the worker replays it automatically. Capped at `max_buffer_bytes`
(default 100 MB).

### Metrics

```python
stats = client.get_stats()
print(stats.enqueued, stats.sent, stats.dropped, stats.failed, stats.sampled)
```

### Graceful Shutdown

```python
client.close()                  # stop → drain queue → send → buffer remainder
# or use it as a context manager:
with ELSClient(api_key="…", app_slug="…") as client:
    client.info("scoped work")
```

`close()` also runs automatically via an `atexit` hook.

## Versioning

The `app_version` field powers ELS analytics for **regression detection**
("which errors first appeared in the latest release") and version-aware
timelines. ELS accepts **any string up to 128 characters** and auto-detects the
format:

| Type | Examples |
|---|---|
| `date-compact` | `20260507120000` |
| `semver` | `1.2.3`, `1.0.0-rc.1` |
| `calver` | `2026.05`, `26.05.07` |
| `git-sha` | `a1b2c3d` |
| `prefixed` | `v1.2.3`, `release-2026.05` |
| `opaque` | `production`, `nightly` |

Recommended: inject the build version via your CI and read it with
`os.environ.get("BUILD_VERSION")`.

## Configuration

```python
ELSClient(
    api_key,                  # required
    app_slug,                 # required

    # Identity
    deployment_env="DEV",     # DEV | STAGING | PRODUCTION
    service_name=None,
    app_version=None,         # any string up to 128 chars (see Versioning)

    # Batching
    batch_size=50,            # max entries per request
    flush_interval=5.0,       # seconds before a partial batch is flushed
    queue_capacity=10_000,    # in-memory queue size (drop-oldest when full)

    # Retry
    max_retries=3,
    retry_base_delay=1.0,     # seconds, doubles each attempt
    timeout=10.0,             # per-request HTTP timeout

    # Filtering
    min_level=None,           # e.g. Level.WARNING
    sample_rate=1.0,          # 0.0–1.0, critical always passes

    # Buffering
    buffer_dir=None,          # default: tempfile.gettempdir()
    max_buffer_bytes=100*1024*1024,

    # Defaults
    default_level="error",
    default_source="server",

    # Auth / hooks
    auth_header="bearer",     # or "x-api-key"
    before_send=None,         # callable(entry) -> entry | None (drop)
    on_error=None,            # callable(exc) for internal errors
    auto_start=True,
)
```

## Migration

### From the standard `logging`

Keep your existing calls; just add the handler:

```python
import logging
from inso_els import ELSClient, ELSHandler

logging.getLogger().addHandler(ELSHandler(ELSClient(api_key="…", app_slug="api")))
logging.info("user logged in", extra={"user_id": 42})  # extra → meta
```

### From sentry-sdk

| sentry-sdk | ELS |
|---|---|
| `sentry_sdk.init(dsn=...)` | `ELSClient(api_key=..., app_slug=...)` |
| `sentry_sdk.capture_exception(e)` | `client.capture_error(e)` |
| `sentry_sdk.capture_message(m, level)` | `client.capture_message(m, level)` |
| `sentry_sdk.set_user({...})` | `client.set_user(id, email=...)` |
| `traces_sample_rate` | `sample_rate` (events, not traces) |
| `before_send` | `before_send` |

## Examples

- [`examples/quickstart.py`](examples/quickstart.py) — init, capture, message, close
- [`examples/levels.py`](examples/levels.py) — all severity levels + shortcuts
- [`examples/logging_handler.py`](examples/logging_handler.py) — stdlib logging → ELS
- [`examples/request_context.py`](examples/request_context.py) — Flask/FastAPI header extraction
- [`examples/send_sync.py`](examples/send_sync.py) — guaranteed delivery for critical events
- [`examples/filtering_sampling.py`](examples/filtering_sampling.py) — min_level + sampling
- [`examples/before_send_redaction.py`](examples/before_send_redaction.py) — redact PII before send
- [`examples/user_context.py`](examples/user_context.py) — attach user identity
- [`examples/disk_buffer.py`](examples/disk_buffer.py) — offline buffering + replay
- [`examples/health_and_stats.py`](examples/health_and_stats.py) — health check + metrics
- [`examples/graceful_shutdown.py`](examples/graceful_shutdown.py) — context manager + flush

## Why ELS

ELS is a focused logging SaaS, not a full observability suite. It optimises for
capture speed, AI-driven triage, and a low integration cost.

- **Zero runtime dependencies.** Standard library only — no `requests`, no `urllib3`.
- **Non-blocking.** A background thread batches and ships; capture calls return immediately and never raise.
- **AI-assisted diagnosis** on every stack trace, out of the box.
- **5-minute integration.** `pip install` + one constructor.

## Other ELS SDKs

Same wire format, same dashboard — pick by stack.

**Python** (this repo)
- [`inso-els`](https://github.com/official-inso/els-python) — this SDK

**Node.js family**
- [`@inso_web/els-client`](https://github.com/official-inso/els-client) — base TS / Node / browser client
- [`@inso_web/els-express`](https://github.com/official-inso/els-express) — Express middleware
- [`@inso_web/els-next`](https://github.com/official-inso/els-next) — Next.js helpers
- [`@inso_web/els-nest`](https://github.com/official-inso/els-nest) — NestJS module
- [`@inso_web/els-react`](https://github.com/official-inso/els-react) — React Provider, hooks, ErrorBoundary
- [`@inso_web/els-vue`](https://github.com/official-inso/els-vue) — Vue 3 plugin

**Other stacks**
- [`els-go`](https://github.com/official-inso/els-go) — Go SDK with `slog` handler + HTTP middleware
- [`els-c`](https://github.com/official-inso/els-c) — C SDK (libcurl), for high-throughput / embedded
- [`Inso.Els`](https://github.com/official-inso/els-csharp) — .NET (Core + ASP.NET Core + ILogger)
- [`io.github.official-inso:els-core`](https://github.com/official-inso/els-java) — Java + Spring Boot starter + SLF4J

## Pricing

Free tier — **24-hour log retention**. See **[lk.insoweb.ru](https://lk.insoweb.ru)** for the full tariff matrix.

## License

MIT
