# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.5.2] - 2026-05-21

### Changed

- **Breaking:** full rewrite into a production-grade, **zero-dependency** client
  (the `requests` dependency is gone — standard library only).
- Non-blocking capture API backed by a background worker thread:
  `capture_error()` (auto stack trace), `capture_message()`, `capture()`,
  `send_sync()`, and `debug/info/warning/error/critical` shortcuts. Capture
  calls never block and never raise.
- Background batching (size + interval), exponential-backoff retry with
  `Retry-After` handling, and a JSONL disk buffer that replays on next start.
- `min_level` filtering, `sample_rate` sampling (critical always sent),
  `set_user()` context, `before_send` hook, `on_error` callback, `get_stats()`,
  `health()`, and graceful `close()` / context-manager / `atexit` shutdown.
- `ELSHandler` — a `logging.Handler` that forwards standard-library logs to ELS.
- `fields_from_headers()` now normalizes `language` to its first tag (≤ 20
  chars) and clamps `user_agent` (≤ 1000) and `referrer` (≤ 2000) to the ELS
  schema limits, so a raw header never gets the whole entry rejected.
- `ErrorEntry` uses `__slots__` for a low per-entry memory footprint.
- Server-source entries may omit `url` (the ELS server accepts this).
- Aligned to version 0.5.2 across all ELS SDKs; repository moved to
  `github.com/official-inso/els-python`.

## [0.1.0]

### Added

- Initial synchronous `requests`-based client with `send_error` / `send_batch`.
