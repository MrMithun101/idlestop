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


@pytest.mark.parametrize("declare", [False, True])
def test_real_collection_path_only_prices_verified_assigned_inventory(
    tmp_path, monkeypatch, declare
):
    from idlestop.gpu.mock import MockBackend, load_scenario
    from idlestop.host import HostReading
    from idlestop.reporting import build_report

    clock = FakeClock(1700000000)
    source = MockBackend(load_scenario("multi_gpu_partial"), clock)

    class Backend:
        def sample(self, ts):
            return source.sample(ts)

        def close(self):
            pass

    class Host:
        def collect(self, *args):
            return HostReading(source.batch().host, True, True)

    monkeypatch.setattr("idlestop.daemon.HostCollector", Host)
    config = Config.model_validate(
        {
            "provider": "none",
            "price_per_hour": 2,
            "action": {"full_machine_gpu_uuids": ["GPU-MOCK-0", "GPU-MOCK-1"] if declare else []},
        }
    )
    Daemon(tmp_path, config, clock, backend=Backend()).run(max_samples=31, use_signals=False)
    db = Storage(tmp_path)
    finding = build_report(db, "all", clock.time())["findings"][0]
    assert finding["kind"] == "partial_gpu"
    assert finding["estimated_allocated_idle_dollars"] == ("0.08" if declare else None)
    assert finding["allocation_snapshots"][0]["assigned_inventory_verified"] is declare
    db.close()
