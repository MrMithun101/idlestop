import socket

import pytest

from idlestop.clock import FakeClock
from idlestop.config import Config
from idlestop.daemon import Daemon
from idlestop.storage import Storage


@pytest.mark.parametrize(
    "name,expected",
    [
        ("forgotten_jupyter", "memory_holding"),
        ("spiky_dataloader_bound", "data_loading"),
        ("multi_gpu_partial", "partial_gpu"),
    ],
)
def test_real_daemon_persists_findings_offline(tmp_path, monkeypatch, name, expected):
    monkeypatch.setattr(socket.socket, "connect", lambda *a, **k: pytest.fail("network attempted"))
    config = Config.model_validate({"price_per_hour": 2})
    clock = FakeClock(1700000000)
    Daemon(tmp_path, config, clock, mock=name).run(max_samples=61, use_signals=False)
    database = Storage(tmp_path)
    rows = list(database.diagnoses(0, clock.time()))
    assert len(rows) == 2
    assert {f.kind for _, w, _ in rows for f in w.findings} == {expected}
    assert all(q["hourly_usd"] == "2.0" for _, _, q in rows)
    assert len({session for session, _, _ in rows}) == 1
    assert database.connection.execute("SELECT COUNT(*) FROM stop_actions").fetchone()[0] == 0
    database.close()


def test_diagnosis_disabled_and_no_incomplete_shutdown_findings(tmp_path):
    config = Config.model_validate({"diagnosis": {"enabled": False}})
    clock = FakeClock(1700000000)
    Daemon(tmp_path, config, clock, mock="forgotten_jupyter").run(max_samples=61, use_signals=False)
    database = Storage(tmp_path)
    assert not list(database.diagnoses(0, clock.time()))
    database.close()
    config.diagnosis.enabled = True
    Daemon(tmp_path, config, clock, mock="forgotten_jupyter").run(max_samples=30, use_signals=False)
    database = Storage(tmp_path)
    assert not list(database.diagnoses(0, clock.time()))
    database.close()


def test_monitor_restarts_scope_process_identity_to_separate_sessions(tmp_path):
    clock = FakeClock(1700000000)
    for _ in range(2):
        Daemon(tmp_path, Config(), clock, mock="forgotten_jupyter").run(
            max_samples=31, use_signals=False
        )
    database = Storage(tmp_path)
    rows = list(database.diagnoses(0, clock.time()))
    assert len(rows) == 2 and len({session for session, _, _ in rows}) == 2
    database.close()
