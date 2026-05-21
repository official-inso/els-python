"""Guaranteed delivery for critical events with ``send_sync``.

Unlike the async capture methods, ``send_sync`` blocks until the server confirms
(or the request fails after retries) and returns a boolean. Use it where losing
the event is unacceptable — e.g. a payment failure right before the process may
exit.
"""
from inso_els import ELSClient, ErrorEntry, Level


def main() -> None:
    client = ELSClient(api_key="els_live_demo", app_slug="payments")

    # From a message:
    ok = client.send_sync("payment capture failed", Level.CRITICAL, url="/api/pay")
    if not ok:
        print("WARNING: ELS did not confirm delivery")

    # From a pre-built entry:
    delivered = client.send_sync(
        ErrorEntry(
            message="ledger out of balance",
            level=Level.CRITICAL,
            url="/api/ledger",
            meta={"delta_cents": 17},
        )
    )
    print("delivered:", delivered)

    client.close()


if __name__ == "__main__":
    main()
