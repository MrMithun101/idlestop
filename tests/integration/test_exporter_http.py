import http.client
import threading
import time
from contextlib import contextmanager

import pytest
from typer.testing import CliRunner

from idlestop.cli import app
from idlestop.exporter import CONTENT_TYPE, ExporterServer
from idlestop.storage import Storage


@contextmanager
def endpoint(home):
    server = ExporterServer(home, port=0)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        thread.join(timeout=3)
        server.server_close()


def request(server, method="GET", path="/metrics"):
    conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=3)
    try:
        conn.request(method, path)
        response = conn.getresponse()
        return response.status, response.getheader("Content-Type"), response.read()
    finally:
        conn.close()


def seed(home):
    db = Storage(home)
    db.advance_idle(time.time(), 0, True, 10)
    db.write_status(
        {
            "ts": time.time(),
            "monitor_running": True,
            "known": True,
            "state": "ACTIVE",
            "gpus": [{"uuid": "GPU-SYNTHETIC", "util_gpu": 75}],
        }
    )
    return db


def test_real_loopback_http_scrape_headers_paths_and_read_only_state(tmp_path, capsys):
    db = seed(tmp_path)
    before = db.metric_totals()
    with endpoint(tmp_path) as server:
        code, content_type, body = request(server)
        assert code == 200 and content_type == CONTENT_TYPE
        assert b'idlestop_gpu_utilization{gpu="GPU-SYNTHETIC"} 75' in body
        assert request(server, "HEAD")[2] == b""
        code, _, body = request(server, path="/metrics?token=PRIVATE_SENTINEL")
        assert code == 404 and body == b"not_found\n"
        assert request(server, "POST")[0] == 501
    assert db.metric_totals() == before
    assert "PRIVATE_SENTINEL" not in capsys.readouterr().err
    db.close()


def test_missing_database_503_does_not_create_home(tmp_path):
    home = tmp_path / "missing"
    with endpoint(home) as server:
        assert request(server) == (503, "text/plain; charset=utf-8", b"snapshot_unavailable\n")
    assert not home.exists()


def test_stopped_monitor_exposes_unknown_and_preserves_totals(tmp_path):
    db = seed(tmp_path)
    db.mark_monitor_stopped()
    with endpoint(tmp_path) as server:
        code, _, body = request(server)
        assert code == 200 and b'idlestop_machine_state{state="UNKNOWN"} 1' in body
        assert b"idlestop_gpu_utilization{" not in body
    db.close()


def test_bounded_connection_slots_drop_excess_without_blocking_monitor(tmp_path):
    db = seed(tmp_path)
    with endpoint(tmp_path) as server:
        for _ in range(4):
            assert server.slots.acquire(blocking=False)
        with pytest.raises((http.client.RemoteDisconnected, ConnectionResetError)):
            request(server)
        for _ in range(4):
            server.slots.release()
        assert request(server)[0] == 200
    db.close()


def test_cli_exporter_defaults_and_errors_without_monitor_or_provider_calls(tmp_path, monkeypatch):
    calls = []

    def serve(home, host, port, age, started):
        calls.append((home, host, port, age))
        started(host, port)

    monkeypatch.setattr("idlestop.exporter.serve_exporter", serve)
    monkeypatch.setattr("idlestop.cli.real_backend", lambda: pytest.fail("GPU query"))
    monkeypatch.setattr("idlestop.cli.select_provider", lambda *a: pytest.fail("provider query"))
    result = CliRunner().invoke(app, ["exporter", "--home", str(tmp_path)])
    assert result.exit_code == 0 and "http://127.0.0.1:9877/metrics" in result.output
    assert calls[0][1:] == ("127.0.0.1", 9877, None)
    result = CliRunner().invoke(app, ["exporter", "--stale-after", "bad"])
    assert result.exit_code == 2 and len(calls) == 1
    result = CliRunner().invoke(app, ["exporter", "--port", "0"])
    assert result.exit_code == 2


def test_binding_literal_ip_never_uses_hostname_lookup(tmp_path, monkeypatch):
    import socket

    monkeypatch.setattr(socket, "getfqdn", lambda *a: pytest.fail("reverse DNS"))
    with endpoint(tmp_path):
        pass
    with pytest.raises(ValueError):
        ExporterServer(tmp_path, "localhost", 0)
