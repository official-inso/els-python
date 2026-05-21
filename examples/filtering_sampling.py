"""Control volume with ``min_level`` filtering and ``sample_rate`` sampling."""
from inso_els import ELSClient, Level


def main() -> None:
    client = ELSClient(
        api_key="els_live_demo",
        app_slug="high-traffic",
        # Drop everything below WARNING (debug/info never leave the process).
        min_level=Level.WARNING,
        # Of the remaining non-critical entries, send ~10%. Critical always passes.
        sample_rate=0.1,
    )

    for i in range(1000):
        client.info(f"tick {i}")        # dropped by min_level
        client.warning("slow query")    # ~10% sampled through
    client.critical("oom killer fired")  # always sent

    client.flush(timeout=5.0)
    stats = client.get_stats()
    print("sent:", stats.sent, "sampled-out:", stats.sampled)
    client.close()


if __name__ == "__main__":
    main()
