"""Route the standard library ``logging`` to ELS with no call-site changes."""
import logging

from inso_els import ELSClient, ELSHandler


def main() -> None:
    client = ELSClient(api_key="els_live_demo", app_slug="my-service")

    root = logging.getLogger()
    root.setLevel(logging.INFO)
    root.addHandler(ELSHandler(client))

    logging.info("user logged in", extra={"user_id": 42})  # extra → meta
    logging.warning("disk almost full")

    try:
        raise ValueError("bad input")
    except ValueError:
        # logging.exception attaches the active exception → full stack in ELS.
        logging.exception("request failed")

    client.flush(timeout=5.0)
    client.close()


if __name__ == "__main__":
    main()
