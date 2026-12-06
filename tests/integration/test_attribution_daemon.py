from idlestop.clock import FakeClock
from idlestop.config import Config
from idlestop.daemon import Daemon
from idlestop.gpu.mock import MockBackend, load_scenario
from idlestop.reporting import build_report
from idlestop.storage import Storage


def backend(clock):
    scenario = load_scenario("forgotten_jupyter")
    scenario.segments[0].processes[0].uid = 1000
    return MockBackend(scenario, clock)


def test_real_daemon_opt_in_independent_of_diagnosis_and_startup_grace(tmp_path):
    clock = FakeClock(1700000000)
    config = Config.model_validate(
        {
            "provider": "none",
            "price_per_hour": 2,
            "diagnosis": {"enabled": False},
            "attribution": {"enabled": True},
        }
    )
    Daemon(tmp_path, config, clock, mock="forgotten_jupyter", backend=backend(clock)).run(
        max_samples=8, use_signals=False
    )
    db = Storage(tmp_path)
    payload = build_report(db, "all", clock.time())
    assert payload["estimated_waste_dollars"] == "0.00" and payload["idle_seconds"] == 0
    assert payload["user_attribution"][0]["uid"] == 1000
    assert payload["attribution_gpu_seconds"] == 70  # Includes observed partial minute on stop.
    assert payload["diagnosis_window_count"] == 0
    assert not db.read_status()["monitor_running"]
    db.close()


def test_default_stores_no_user_attribution_even_with_synthetic_uid(tmp_path):
    clock = FakeClock(1700000000)
    Daemon(tmp_path, Config(), clock, mock="forgotten_jupyter", backend=backend(clock)).run(
        max_samples=8, use_signals=False
    )
    db = Storage(tmp_path)
    assert build_report(db, "all", clock.time())["user_attribution"] == []
    assert db.connection.execute("SELECT COUNT(*) FROM attribution_minutes").fetchone()[0] == 0
    db.close()
