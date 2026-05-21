"""Attach user identity to every subsequent entry."""
from inso_els import ELSClient


def main() -> None:
    client = ELSClient(api_key="els_live_demo", app_slug="my-service")

    # Set once per request/session; all captures afterwards carry user.* in meta.
    client.set_user(
        "usr_123",
        email="john@example.com",
        name="John Doe",
        tenant="acme-corp",       # arbitrary extras → meta["user.tenant"]
    )

    client.error("checkout failed", url="/api/checkout")
    # → meta: user.id, user.email, user.name, user.tenant

    client.clear_user()           # e.g. at the end of the request
    client.close()


if __name__ == "__main__":
    main()
