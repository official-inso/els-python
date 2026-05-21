"""Redact sensitive data before an entry leaves the process via ``before_send``.

The hook receives the (already enriched) ErrorEntry. Mutate and return it, or
return ``None`` to drop the entry entirely.
"""
import re

from inso_els import ELSClient, ErrorEntry
from typing import Optional

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


def redact(entry: ErrorEntry) -> Optional[ErrorEntry]:
    # Mask emails in the message.
    entry.message = EMAIL_RE.sub("<email>", entry.message)

    # Drop a noisy health-check log entirely.
    if entry.url == "/healthz":
        return None

    # Strip a secret from meta if present.
    if entry.meta and "authorization" in entry.meta:
        entry.meta = {**entry.meta, "authorization": "<redacted>"}

    return entry


def main() -> None:
    client = ELSClient(
        api_key="els_live_demo",
        app_slug="my-service",
        before_send=redact,
    )

    client.error("login failed for john@example.com")  # email masked
    client.info("ping", url="/healthz")                 # dropped
    client.close()


if __name__ == "__main__":
    main()
