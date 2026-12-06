import json
import os
import signal

import pytest

from idlestop.clock import FakeClock
from idlestop.config import Config
from idlestop.daemon import Daemon, ProcessLock, process_birth, running_pid, stop_daemon
from idlestop.gpu.base import BackendUnavailable
from idlestop.storage import Storage


def test_lock_exclusion_stale_pid_and_release(tmp_path):
    assert running_pid(tmp_path) is None
    assert not stop_daemon(tmp_path)
    lock = ProcessLock(tmp_path)
    lock.acquire()
    try:
        assert running_pid(tmp_path) == os.getpid()
        with pytest.raises(BlockingIOError):
            ProcessLock(tmp_path).acquire()
    finally:
        lock.release()
    assert not (tmp_path / "idlestop.pid").exists()
    assert process_birth(99999999) is None
    (tmp_path / "idlestop.pid").write_text(json.dumps({"pid": os.getpid(), "birth": "stale"}))
    assert running_pid(tmp_path) is None
    (tmp_path / "idlestop.pid").write_text("corrupt")
    assert running_pid(tmp_path) is None


def test_mock_daemon_runs_same_loop_and_flushes_on_shutdown(tmp_path):
    clock = FakeClock()
    config = Config.model_validate({"detection": {"sample_interval": "10s"}})
    daemon = Daemon(tmp_path, config, clock, mock="forgotten_jupyter")
    daemon.run(max_samples=310, use_signals=False)
    assert running_pid(tmp_path) is None
    db = Storage(tmp_path)
    status = db.read_status()
    assert status["mode"] == "DRY RUN" and status["state"] == "IDLE"
    assert status["idle_minutes"] >= 30
    assert db.connection.execute("SELECT COUNT(*) FROM samples").fetchone()[0] > 10
    period = db.connection.execute("SELECT * FROM idle_periods").fetchone()
    assert period["end"] is not None and period["estimated_dollars"] is None
    events = [json.loads(s) for s in (tmp_path / "events.jsonl").read_text().splitlines()]
    assert sum(e["from_state"] == "ACTIVE" and e["to_state"] == "IDLE" for e in events) == 1
    assert "startup grace" in events[0]["reason"]
    assert "machine unchanged" in events[-1]["reason"]
    db.close()


def test_pid_one_is_valid_when_the_daemon_owns_the_lock(tmp_path, monkeypatch):
    lock = ProcessLock(tmp_path)
    lock.acquire()
    try:
        (tmp_path / "idlestop.pid").write_text(json.dumps({"pid": 1, "birth": "container-init"}))
        monkeypatch.setattr("idlestop.daemon.process_birth", lambda pid: "container-init")
        assert running_pid(tmp_path) == 1
    finally:
        lock.release()


def test_daemon_pause_control_and_restart_grace(tmp_path):
    db = Storage(tmp_path)
    db.request("pause", 1_800_000_000, 7200)
    db.close()
    clock = FakeClock()
    Daemon(tmp_path, Config(), clock, mock="forgotten_jupyter").run(
        max_samples=400, use_signals=False
    )
    db = Storage(tmp_path)
    assert db.read_status()["state"] == "ACTIVE"
    assert db.controls(clock.time(), clock.monotonic()).pause_until > clock.time()
    db.close()
    Daemon(tmp_path, Config(), clock, mock="forgotten_jupyter").run(
        max_samples=2, use_signals=False
    )
    db = Storage(tmp_path)
    assert db.read_status()["state"] == "ACTIVE"
    db.close()


def test_signal_handler_and_backend_initialization_failure_cleanup(tmp_path, monkeypatch):
    daemon = Daemon(tmp_path, Config())
    daemon._handle_signal(signal.SIGTERM, None)
    assert daemon.stopping
    monkeypatch.setattr(
        "idlestop.daemon.real_backend",
        lambda: (_ for _ in ()).throw(BackendUnavailable("not installed")),
    )
    with pytest.raises(BackendUnavailable):
        Daemon(tmp_path, Config()).run(use_signals=False)
    assert not (tmp_path / "idlestop.pid").exists()


def test_error_mid_run_backoff_and_recovery_never_marked_idle(tmp_path, batch):
    from idlestop.gpu.base import GpuReading

    class Backend:
        def __init__(self):
            self.calls = 0
            self.closed = False

        def sample(self, ts):
            self.calls += 1
            if self.calls < 3:
                return GpuReading([], frozenset({"GPU-0"}), ("NVML error",))
            return GpuReading(batch(ts).gpus, frozenset({"GPU-0"}))

        def close(self):
            self.closed = True

    backend = Backend()
    clock = FakeClock()
    Daemon(tmp_path, Config(), clock, backend=backend).run(max_samples=5, use_signals=False)
    assert backend.closed and clock.monotonic() >= 50
    text = (tmp_path / "events.jsonl").read_text()
    assert "unknown is active" in text and "telemetry recovered" in text
    assert '"to_state": "IDLE"' not in text


def test_gpu_error_backoff_does_not_delay_cancelled_hook_cleanup(
    tmp_path, fake_provider, inline_worker, monkeypatch
):
    from dataclasses import replace

    from idlestop.gpu.mock import MockBackend, load_scenario
    from idlestop.hooks import CommandResult

    clock = FakeClock()
    times = {}

    class Hook:
        def __init__(self, *args):
            times["started"] = clock.monotonic()

        def cancel(self, now):
            times.setdefault("cancelled", now)

        def poll(self, now):
            if "cancelled" in times and now >= times["cancelled"] + 1:
                times["cleaned"] = now
                return CommandResult(False, "cancelled", "", "")
            return None

        def close(self):
            pass

    class FailingMock(MockBackend):
        def batch(self):
            result = super().batch()
            return (
                replace(result, errors=("synthetic telemetry error",))
                if clock.monotonic() >= 72
                else result
            )

    monkeypatch.setattr("idlestop.enforcement.Command", Hook)
    config = Config(
        enforce=True,
        provider="runpod",
        detection={"startup_grace": 1, "idle_window": 10},
        action={"cancel_window": 1, "pre_stop_hook": "synthetic-hook"},
    )
    provider = fake_provider()
    Daemon(
        tmp_path,
        config,
        clock,
        backend=FailingMock(load_scenario("forgotten_jupyter"), clock),
        provider=provider,
        worker=inline_worker(),
    ).run(max_samples=30, use_signals=False)
    assert times["cleaned"] - times["cancelled"] == 1
    assert not provider.stops
