import json
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Barrier

import pytest

from idlestop.detector import Detection
from idlestop.policy import Transition
from idlestop.storage import Storage


def transition(ts, before="ACTIVE", after="IDLE"):
    return Transition(ts, before, after, "human-readable reason", 30, 0, 0.01)


def test_event_outbox_idle_accounting_and_same_state_messages(tmp_path):
    db = Storage(tmp_path)
    assert db.connection.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    event_id = db.record_transition(transition(100))
    db.record_message(110, "IDLE", "control acknowledged")
    assert db.connection.execute("SELECT COUNT(*) FROM idle_periods").fetchone()[0] == 1
    assert db.connection.execute("SELECT end FROM idle_periods").fetchone()[0] is None
    db.record_transition(transition(200, "IDLE", "ACTIVE"))
    row = db.connection.execute("SELECT * FROM idle_periods").fetchone()
    assert row["duration"] == 100 and row["outcome"] == "resumed"
    assert row["estimated_dollars"] is None
    lines = [json.loads(s) for s in (tmp_path / "events.jsonl").read_text().splitlines()]
    assert lines[0]["event_id"] == event_id and len(lines) == 3
    db.mirror_events()
    assert len((tmp_path / "events.jsonl").read_text().splitlines()) == 3
    db.write_status({"mode": "DRY RUN"})
    assert db.read_status() == {"mode": "DRY RUN"}
    db.close()


def test_controls_concurrent_connections_acknowledgement_and_restart(tmp_path):
    daemon = Storage(tmp_path)
    cli = Storage(tmp_path)
    request = cli.request("pause", 100, 7200)
    controls = daemon.controls(100, 0)
    assert controls.pause_until == 7300 and controls.acknowledged == (request,)
    assert controls.cancelled
    assert not daemon.controls(110, 10).acknowledged
    daemon.close()
    daemon = Storage(tmp_path)
    assert daemon.controls(120, 0).pause_until == 7300
    cli.request("resume", 130)
    assert daemon.controls(130, 10).pause_until == 0
    cli.request("cancel", 140)
    assert daemon.controls(140, 20).cancelled
    cli.close()
    daemon.close()


def test_clock_jump_does_not_expire_pause_early(tmp_path):
    db = Storage(tmp_path)
    db.request("pause", 100, 100)
    db.controls(100, 0)
    control = db.controls(10_000, 10)
    assert control.clock_jump and control.pause_until == 10090
    db.close()


def test_minute_machine_gpu_aggregates_partial_flush_and_retention(tmp_path, batch):
    db = Storage(tmp_path)
    detection = Detection(True, True, True, "idle", 1800, 1, 0, 0.01)
    for ts in (120, 130, 140):
        item = batch(ts)
        item = replace(item, metadata={"idle:GPU-0": "true"})
        db.add_sample(item, detection, "IDLE")
    db.add_sample(batch(180, gpu=50), replace(detection, avg_util=50), "ACTIVE")
    row = db.connection.execute("SELECT * FROM samples WHERE ts=120").fetchone()
    assert row["sample_count"] == 3 and row["avg_util"] == 0
    assert db.connection.execute("SELECT idle_fraction FROM gpu_sample_minutes").fetchone()[0] == 1
    db.record_transition(transition(120))
    db.finish_idle(180)
    db.close()
    db = Storage(tmp_path)
    assert db.connection.execute("SELECT sample_count FROM samples WHERE ts=180").fetchone()[0] == 1
    db.cleanup(181)
    for table in ("samples", "gpu_sample_minutes", "events", "idle_periods"):
        assert db.connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    db.close()


def test_unknown_samples_are_not_persisted_as_zero_utilization(tmp_path, batch):
    db = Storage(tmp_path)
    unknown = Detection(False, False, False, "unknown", 0, 0, 0, None)
    db.add_sample(batch(0, errors=("failed",)), unknown, "ACTIVE")
    db.flush_samples()
    assert db.connection.execute("SELECT COUNT(*) FROM samples").fetchone()[0] == 0
    assert db.read_status() is None
    db.close()


def test_future_schema_refused(tmp_path):
    db = Storage(tmp_path)
    db.connection.execute("INSERT INTO schema_version VALUES (999)")
    db.connection.commit()
    db.close()
    with pytest.raises(ValueError, match="newer"):
        Storage(tmp_path)


def test_concurrent_first_connections_serialize_schema_version_check(tmp_path, monkeypatch):
    original = sqlite3.connect
    simultaneous_reads = Barrier(2)

    class RacingConnection(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            cursor = super().execute(sql, parameters)
            if sql == "SELECT MAX(version) FROM schema_version" and not self.in_transaction:
                # Force the old race: both unlocked readers observe version zero.
                simultaneous_reads.wait(timeout=5)
            return cursor

    def connect(*args, **kwargs):
        return original(*args, **kwargs, factory=RacingConnection)

    monkeypatch.setattr(sqlite3, "connect", connect)

    def initialize():
        database = Storage(tmp_path)
        version = database.connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[
            0
        ]
        database.close()
        return version

    with ThreadPoolExecutor(max_workers=2) as executor:
        assert list(executor.map(lambda _: initialize(), range(2))) == [2, 2]


def test_restart_in_same_minute_merges_partial_aggregates(tmp_path, batch):
    detection = Detection(True, True, True, "idle", 1800, 1, 0, 0.01)
    db = Storage(tmp_path)
    db.add_sample(batch(120, gpu=0, metadata={"idle:GPU-0": "true"}), detection, "IDLE")
    db.close()
    db = Storage(tmp_path)
    db.add_sample(batch(130, gpu=100), detection, "ACTIVE")
    db.close()
    db = Storage(tmp_path)
    machine = db.connection.execute("SELECT * FROM samples").fetchone()
    gpu = db.connection.execute("SELECT * FROM gpu_sample_minutes").fetchone()
    assert machine["sample_count"] == gpu["sample_count"] == 2
    assert machine["avg_util"] == gpu["avg_util"] == 50
    assert gpu["idle_fraction"] == 0.5 and machine["state"] == "ACTIVE"
    db.close()
