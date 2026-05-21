"""Connectivity check and runtime metrics."""
from inso_els import ELSClient


def main() -> None:
    client = ELSClient(api_key="els_live_demo", app_slug="my-service")

    if client.health():
        print("ELS reachable")
    else:
        print("ELS unreachable — entries will buffer to disk")

    for i in range(5):
        client.info(f"event {i}")
    client.flush(timeout=5.0)

    s = client.get_stats()
    print(
        "enqueued=%d sent=%d dropped=%d failed=%d sampled=%d"
        % (s.enqueued, s.sent, s.dropped, s.failed, s.sampled)
    )
    print("as_dict:", s.as_dict())

    client.close()


if __name__ == "__main__":
    main()
