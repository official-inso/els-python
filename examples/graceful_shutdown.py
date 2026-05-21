"""Graceful shutdown patterns: context manager, explicit close, atexit."""
from inso_els import ELSClient


def with_context_manager() -> None:
    # Best for scoped work — close() runs on exit, flushing the queue.
    with ELSClient(api_key="els_live_demo", app_slug="batch-job") as client:
        for i in range(100):
            client.info(f"processed {i}")
    # queue drained + remaining entries sent (or buffered to disk) here


def with_explicit_close() -> None:
    client = ELSClient(api_key="els_live_demo", app_slug="daemon")
    try:
        client.warning("starting up")
        # ... long-running work ...
    finally:
        # Stops new captures, drains the queue, sends the remainder, and
        # persists anything still unsent to the disk buffer.
        client.close(timeout=10.0)


def rely_on_atexit() -> None:
    # If you forget to call close(), an atexit hook flushes on interpreter exit.
    client = ELSClient(api_key="els_live_demo", app_slug="script")
    client.error("fire and forget")


if __name__ == "__main__":
    with_context_manager()
    with_explicit_close()
    rely_on_atexit()
