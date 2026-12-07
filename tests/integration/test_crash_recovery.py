"""Real SIGKILL boundaries; only disposable homes, synthetic state and offline mocks."""

import json
import sqlite3
import subprocess
import sys
import time

import pytest

from idlestop.clock import FakeClock
from idlestop.config import Config
from idlestop.daemon import Daemon, running_pid
from idlestop.reporting import build_report
from idlestop.storage import Storage


def killed_at_marker(source, home, marker):
    process = subprocess.Popen(
        [sys.executable, "-c", source, str(home), str(marker)],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        deadline = time.monotonic() + 10
        while not marker.exists():
            if process.poll() is not None:
                pytest.fail(str(process.communicate()))
            assert time.monotonic() < deadline, "child never reached the intended crash boundary"
            time.sleep(0.02)
        process.kill()
        process.communicate(timeout=5)
        assert process.returncode == -9
    finally:
        if process.poll() is None:
            process.kill()
            process.communicate(timeout=5)


@pytest.mark.parametrize("version", range(0, 6))
def test_sigkill_mid_migration_preserves_old_database_and_allows_retry(legacy_database, version):
    home = legacy_database(version)
    with sqlite3.connect(home / "idlestop.db") as connection:
        before = list(connection.iterdump())
    source = r"""
import sqlite3, sys, time
from pathlib import Path
from idlestop.storage import Storage
home, marker = map(Path, sys.argv[1:])
original = sqlite3.connect
class PausedConnection(sqlite3.Connection):
    def execute(self, sql, parameters=()):
        cursor = super().execute(sql, parameters)
        if sql == "INSERT INTO schema_version VALUES (NEXT_VERSION)":
            marker.write_text("uncommitted migration reached")
            time.sleep(60)
        return cursor
sqlite3.connect = lambda *a, **kw: original(*a, **kw, factory=PausedConnection)
Storage(home)
""".replace("NEXT_VERSION", str(version + 1))
    killed_at_marker(source, home, home / "ready")
    with sqlite3.connect(home / "idlestop.db") as connection:
        assert list(connection.iterdump()) == before
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    db = Storage(home)
    assert db.connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == 6
    db.close()


def test_sigkill_after_event_fsync_replays_without_claiming_exactly_once(tmp_path):
    source = r"""
import os, sys, time
from pathlib import Path
from idlestop.storage import Storage
home, marker = map(Path, sys.argv[1:])
real_fsync = os.fsync
storage = Storage(home)
def pause_after_fsync(fd):
    real_fsync(fd)
    marker.write_text("file durable, database acknowledgement not committed")
    time.sleep(60)
os.fsync = pause_after_fsync
storage.record_message(100, "ACTIVE", "committed event survived SIGKILL")
"""
    killed_at_marker(source, tmp_path, tmp_path / "ready")
    path = tmp_path / "events.jsonl"
    first = [json.loads(line) for line in path.read_text().splitlines()]
    with sqlite3.connect(tmp_path / "idlestop.db") as connection:
        assert connection.execute("SELECT mirrored FROM events").fetchone()[0] == 0
    db = Storage(tmp_path)
    db.mirror_events()
    db.close()
    lines = [json.loads(line) for line in path.read_text().splitlines()]
    assert len(first) == 1 and lines == first + first
    with sqlite3.connect(tmp_path / "idlestop.db") as connection:
        assert connection.execute("SELECT mirrored FROM events").fetchone()[0] == 1
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"


def test_killed_idle_daemon_restarts_with_grace_and_no_replayed_external_work(tmp_path):
    source = r"""
import sys, time
from pathlib import Path
from idlestop.clock import FakeClock
from idlestop.config import Config
from idlestop.daemon import Daemon
home, marker = map(Path, sys.argv[1:])
class PausedClock(FakeClock):
    def sleep(self, seconds):
        super().sleep(seconds)
        if self.monotonic() >= 130:
            marker.write_text("persisted idle heartbeat; no graceful cleanup")
            time.sleep(60)
config = Config(provider="none", price_per_hour=2,
                detection={"startup_grace":10,"idle_window":30})
Daemon(home, config, PausedClock(), mock="forgotten_jupyter").run(use_signals=False)
"""
    killed_at_marker(source, tmp_path, tmp_path / "ready")
    # The lock was released by the OS, while the stale pidfile remains.
    assert (tmp_path / "idlestop.pid").exists()
    assert running_pid(tmp_path) is None
    db = Storage(tmp_path)
    status = db.read_status()
    assert status["state"] == "IDLE" and status["monitor_running"] is True
    period = db.current_idle()
    assert period is not None and period["observed_until"] > period["start"]
    observed_end = period["observed_until"]
    totals = db.metric_totals()
    # A crash can occur after claiming an external operation but before recording
    # its result. These are synthetic persisted claims, never real dispatches.
    notification = db.claim_notification(period["id"], "ntfy", observed_end, 1)
    action = db.begin_stop_action(period["id"], "runpod", "synthetic-pod", "stop", observed_end)
    db.connection.close()  # Do not invoke graceful recovery before restarting.

    # Fail immediately if this offline restart tries a provider or notification.
    import socket
    from unittest.mock import patch

    restarted = FakeClock(start=observed_end + 3600)
    with patch.object(socket.socket, "connect", side_effect=AssertionError("unexpected network")):
        Daemon(
            tmp_path, Config(provider="none", price_per_hour=2), restarted, mock="forgotten_jupyter"
        ).run(max_samples=2, use_signals=False)
    assert not (tmp_path / "idlestop.pid").exists()
    db = Storage(tmp_path)
    closed = db.connection.execute(
        "SELECT * FROM idle_periods WHERE id=?", (period["id"],)
    ).fetchone()
    assert closed["end"] == observed_end
    assert closed["duration"] == observed_end - period["start"]
    assert db.read_status()["state"] == "ACTIVE" and db.read_status()["monitor_running"] is False
    assert db.metric_totals() == totals
    assert db.connection.execute(
        "SELECT status,detail FROM notification_attempts WHERE id=?", (notification,)
    ).fetchone()[:] == ("interrupted", "delivery_unknown")
    assert db.connection.execute(
        "SELECT status,accepted_at FROM stop_actions WHERE id=?", (action,)
    ).fetchone()[:] == ("delivery_unknown", None)
    assert build_report(db, "all", restarted.time())["estimated_saved_dollars"] == "0.00"
    assert "startup grace reapplied" in (tmp_path / "events.jsonl").read_text()
    db.close()
