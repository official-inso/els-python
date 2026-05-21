"""All severity levels and the logger-style shortcuts."""
from inso_els import ELSClient, Level


def main() -> None:
    client = ELSClient(api_key="els_live_demo", app_slug="my-service")

    # Shortcuts — each is a message at a fixed level (non-blocking).
    client.debug("cache warm")
    client.info("user logged in", meta={"user_id": 42})
    client.warning("retry budget low")
    client.error("validation failed")          # a *message* at error level
    client.critical("disk full")

    # Equivalent explicit form:
    client.capture_message("explicit info", Level.INFO)

    # To capture an exception WITH a stack trace, use capture_error instead:
    try:
        1 / 0
    except ZeroDivisionError:
        client.capture_error(level=Level.CRITICAL, url="/compute")

    client.close()


if __name__ == "__main__":
    main()
