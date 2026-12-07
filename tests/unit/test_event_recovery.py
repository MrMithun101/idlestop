"""Recover SQLite's event outbox without swallowing records behind a torn append."""

import json

import pytest
from typer.testing import CliRunner

from idlestop.cli import app
from idlestop.storage import Storage


@pytest.mark.parametrize("tail", [b'{"ts": 1', b'{"reason": "\xe2\x82', b'{"ts": 1}\n'])
def test_pending_event_after_torn_jsonl_remains_a_separate_record(tmp_path, tail):
    db = Storage(tmp_path)
    path = tmp_path / "events.jsonl"
    path.write_bytes(tail)
    # SQLite commit survived; an earlier process died part way through the mirror.
    payload = {
        "ts": 2,
        "from_state": "ACTIVE",
        "to_state": "ACTIVE",
        "reason": "recovered event",
        "idle_minutes": 0,
        "avg_util": 0,
        "network_mbps": None,
    }
    with db.connection:
        db.connection.execute(
            "INSERT INTO events(ts,payload) VALUES(?,?)", (2, json.dumps(payload))
        )
    db.mirror_events()
    lines = path.read_bytes().splitlines()
    assert json.loads(lines[-1])["reason"] == "recovered event"
    assert path.read_bytes().startswith(tail)
    assert db.connection.execute("SELECT mirrored FROM events").fetchone()[0] == 1
    assert path.stat().st_mode & 0o777 == 0o600
    result = CliRunner().invoke(app, ["logs", "--home", str(tmp_path)])
    assert result.exit_code == 0, result.exception
    assert "recovered event" in result.stdout
    db.close()


def test_logs_can_skip_an_interrupted_utf8_record_without_database_writes(tmp_path):
    path = tmp_path / "events.jsonl"
    path.write_bytes(
        b'{"reason": "\xe2\x82\n' + b'{"ts":2,"from_state":"ACTIVE",'
        b'"to_state":"ACTIVE","reason":"complete record"}\n'
    )
    result = CliRunner().invoke(app, ["logs", "--home", str(tmp_path)])
    assert result.exit_code == 0, result.exception
    assert "Skipped an incomplete event line" in result.stdout
    assert "complete record" in result.stdout
    assert not (tmp_path / "idlestop.db").exists()


def test_failed_fsync_leaves_outbox_pending_for_a_later_replay(tmp_path, monkeypatch):
    import os

    db = Storage(tmp_path)
    original = os.fsync
    monkeypatch.setattr(os, "fsync", lambda _: (_ for _ in ()).throw(OSError("synthetic I/O")))
    with pytest.raises(OSError, match="synthetic"):
        db.record_message(1, "ACTIVE", "durable database event")
    assert db.connection.execute("SELECT mirrored FROM events").fetchone()[0] == 0
    assert not db.connection.in_transaction
    monkeypatch.setattr(os, "fsync", original)
    db.close()
    reopened = Storage(tmp_path)
    reopened.mirror_events()
    assert reopened.connection.execute("SELECT mirrored FROM events").fetchone()[0] == 1
    lines = [json.loads(s) for s in (tmp_path / "events.jsonl").read_text().splitlines()]
    # At-least-once mirror: an unacknowledged complete append can be replayed.
    assert len(lines) == 2 and lines[0] == lines[1]
    reopened.close()


def test_concurrent_mirrors_serialize_before_selecting_pending_events(tmp_path, monkeypatch):
    import os
    from concurrent.futures import ThreadPoolExecutor, TimeoutError
    from threading import Event

    db = Storage(tmp_path)
    with db.connection:
        db.connection.execute(
            "INSERT INTO events(ts,payload) VALUES(1,?)",
            (json.dumps({"ts": 1, "reason": "one event"}),),
        )
    db.connection.close()
    fsync_entered, release_fsync, second_entered = Event(), Event(), Event()
    original = os.fsync

    def blocked_fsync(fd):
        if not fsync_entered.is_set():
            fsync_entered.set()
            assert release_fsync.wait(5)
        original(fd)

    monkeypatch.setattr(os, "fsync", blocked_fsync)

    # Open both connections before blocking the first writer; initialization also
    # takes a write transaction and must not be mistaken for mirror serialization.
    ready, run_first, run_second = Event(), Event(), Event()

    def mirror(first):
        database = Storage(tmp_path)
        if not first:
            ready.set()
        assert (run_first if first else run_second).wait(5)
        if not first:
            second_entered.set()
        try:
            database.mirror_events()
        finally:
            database.connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(mirror, True)
        second = pool.submit(mirror, False)
        try:
            assert ready.wait(5)
            run_first.set()
            assert fsync_entered.wait(5)
            run_second.set()
            assert second_entered.wait(5)
            # No second SELECT/append can complete while the first batch is open.
            with pytest.raises(TimeoutError):
                second.result(timeout=0.2)
        finally:
            release_fsync.set()
            run_first.set()
            run_second.set()
        first.result(timeout=5)
        second.result(timeout=5)
    assert len((tmp_path / "events.jsonl").read_text().splitlines()) == 1
