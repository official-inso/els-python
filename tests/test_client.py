import http.server
import os
import socket
import threading
import time

import pytest

from inso_els import ELSClient, Level


class _Handler(http.server.BaseHTTPRequestHandler):
    def _record(self, body):
        self.server.requests.append(
            {"path": self.path, "headers": dict(self.headers), "body": body}
        )

    def do_POST(self):  # noqa: N802
        import json

        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length).decode("utf-8")
        self._record(json.loads(raw))
        self.send_response(self.server.status_code)
        self.end_headers()
        self.wfile.write(b"{}")

    def do_GET(self):  # noqa: N802
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *args):  # silence
        pass


class MockELS:
    def __init__(self, status_code=201):
        self.server = http.server.HTTPServer(("127.0.0.1", 0), _Handler)
        self.server.requests = []
        self.server.status_code = status_code
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self):
        return f"http://127.0.0.1:{self.port}"

    @property
    def requests(self):
        return self.server.requests

    def all_entries(self):
        entries = []
        for req in self.requests:
            body = req["body"]
            if "errors" in body:
                entries.extend(body["errors"])
            else:
                entries.append(body)
        return entries

    def stop(self):
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def mock_els():
    srv = MockELS()
    old = os.environ.get("ELS_ENDPOINT")
    os.environ["ELS_ENDPOINT"] = srv.url
    yield srv
    if old is None:
        os.environ.pop("ELS_ENDPOINT", None)
    else:
        os.environ["ELS_ENDPOINT"] = old
    srv.stop()


def _client(**kw):
    kw.setdefault("max_retries", 0)
    kw.setdefault("retry_base_delay", 0.0)
    kw.setdefault("flush_interval", 0.1)
    return ELSClient(api_key="els_live_test", app_slug="test-app", **kw)


def test_capture_message_batches_and_sends(mock_els):
    c = _client()
    c.info("hello world")
    assert c.flush(2.0)
    c.close()
    entries = mock_els.all_entries()
    assert any(e["message"] == "hello world" and e["level"] == "info" for e in entries)
    e = entries[0]
    assert e["appSlug"] == "test-app"
    assert mock_els.requests[0]["path"].endswith("/errors/batch")
    assert mock_els.requests[0]["headers"]["Authorization"] == "Bearer els_live_test"


def test_server_entry_without_url_is_sent(mock_els):
    c = _client()
    c.error("no url here")
    assert c.flush(2.0)
    c.close()
    e = mock_els.all_entries()[0]
    assert e["source"] == "server"
    assert "url" not in e


def test_capture_error_includes_stack(mock_els):
    c = _client()
    try:
        raise ValueError("kaboom")
    except ValueError:
        c.capture_error()
    assert c.flush(2.0)
    c.close()
    e = mock_els.all_entries()[0]
    assert e["message"] == "kaboom"
    assert e["level"] == "error"
    assert "ValueError" in e["stack"]


def test_min_level_filters(mock_els):
    c = _client(min_level=Level.WARNING)
    c.debug("drop me")
    c.info("drop me too")
    c.warning("keep me")
    assert c.flush(2.0)
    c.close()
    msgs = [e["message"] for e in mock_els.all_entries()]
    assert msgs == ["keep me"]


def test_sampling_drops_non_critical_but_keeps_critical(mock_els):
    c = _client(sample_rate=0.0001)
    for _ in range(20):
        c.info("maybe dropped")
    c.critical("always sent")
    assert c.flush(2.0)
    c.close()
    msgs = [e["message"] for e in mock_els.all_entries()]
    assert "always sent" in msgs
    stats = c.get_stats()
    assert stats.sampled >= 1


def test_user_context_attached(mock_els):
    c = _client()
    c.set_user("u1", email="a@b.c", tenant="acme")
    c.info("with user")
    assert c.flush(2.0)
    c.close()
    e = mock_els.all_entries()[0]
    assert e["meta"]["user.id"] == "u1"
    assert e["meta"]["user.email"] == "a@b.c"
    assert e["meta"]["user.tenant"] == "acme"


def test_send_sync_returns_true_on_success(mock_els):
    c = _client()
    ok = c.send_sync("critical thing", Level.CRITICAL, url="/pay")
    c.close()
    assert ok is True
    e = mock_els.all_entries()[0]
    assert e["message"] == "critical thing"
    assert e["url"] == "/pay"


def test_health_ok(mock_els):
    c = _client()
    assert c.health() is True
    c.close()


def test_before_send_can_drop(mock_els):
    c = _client(before_send=lambda e: None)
    c.info("should be dropped")
    assert c.flush(2.0)
    c.close()
    assert mock_els.all_entries() == []


def test_x_api_key_auth(mock_els):
    c = _client(auth_header="x-api-key")
    c.info("auth test")
    assert c.flush(2.0)
    c.close()
    assert mock_els.requests[0]["headers"]["X-API-Key"] == "els_live_test"


def test_capture_does_not_raise_on_bad_fields(mock_els):
    errors = []
    c = _client(on_error=errors.append)
    c.capture_message("oops", unknown_field=123)  # invalid kwarg
    c.close()
    assert any(isinstance(e, TypeError) for e in errors)


def test_disk_buffer_persists_and_replays(tmp_path):
    free = socket.socket()
    free.bind(("127.0.0.1", 0))
    dead_port = free.getsockname()[1]
    free.close()

    buf_dir = str(tmp_path)
    os.environ["ELS_ENDPOINT"] = f"http://127.0.0.1:{dead_port}"
    try:
        c1 = _client(buffer_dir=buf_dir)
        c1.error("buffered entry")
        c1.flush(2.0)
        c1.close()
        buffer_file = os.path.join(buf_dir, ".els-buffer.jsonl")
        assert os.path.exists(buffer_file)
        with open(buffer_file) as fh:
            assert "buffered entry" in fh.read()

        srv = MockELS()
        os.environ["ELS_ENDPOINT"] = srv.url
        c2 = _client(buffer_dir=buf_dir)
        time.sleep(0.5)
        c2.flush(2.0)
        c2.close()
        msgs = [e["message"] for e in srv.all_entries()]
        assert "buffered entry" in msgs
        assert not os.path.exists(buffer_file)
        srv.stop()
    finally:
        os.environ.pop("ELS_ENDPOINT", None)
