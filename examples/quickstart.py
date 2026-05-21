"""Minimal quickstart: init, capture an error, log a message, flush on exit."""
import os

from inso_els import ELSClient


def main() -> None:
    client = ELSClient(
        api_key=os.environ.get("ELS_API_KEY", "els_live_demo"),
        app_slug="my-service",
        deployment_env="PRODUCTION",
        app_version=os.environ.get("BUILD_VERSION"),
    )

    try:
        raise RuntimeError("something broke")
    except RuntimeError:
        # No argument → captures the exception currently being handled, with a
        # full stack trace. Non-blocking.
        client.capture_error(url="/api/users")

    client.info("service started", meta={"pid": os.getpid()})

    # Block until everything queued so far is delivered (optional; close() also
    # flushes). atexit will call close() automatically if you forget.
    client.flush(timeout=5.0)
    client.close()


if __name__ == "__main__":
    main()
