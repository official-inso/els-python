"""Offline buffering: entries survive an unreachable server and replay later.

When a batch fails to send after retries, it is appended to
``<buffer_dir>/.els-buffer.jsonl``. The next client started with the same
``buffer_dir`` replays it on startup. This example points at a dead port to
force buffering, then shows the file.
"""
import os
import tempfile

from inso_els import ELSClient


def main() -> None:
    buffer_dir = tempfile.mkdtemp(prefix="els-demo-")

    # Point at an unreachable endpoint to force the disk-buffer path.
    os.environ["ELS_ENDPOINT"] = "http://127.0.0.1:9"  # discard port, refuses

    client = ELSClient(
        api_key="els_live_demo",
        app_slug="my-service",
        buffer_dir=buffer_dir,
        max_retries=0,
    )
    client.error("this will be buffered to disk")
    client.flush(timeout=5.0)
    client.close()

    path = os.path.join(buffer_dir, ".els-buffer.jsonl")
    print("buffered file exists:", os.path.exists(path))
    if os.path.exists(path):
        print(open(path).read())

    # On the next run with a reachable endpoint and the same buffer_dir, the
    # worker would replay these entries automatically on startup.


if __name__ == "__main__":
    main()
