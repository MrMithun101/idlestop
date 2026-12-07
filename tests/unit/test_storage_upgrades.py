"""Upgrade fixed historical inputs, preserving evidence and conservative accounting."""

import json
import sqlite3
from decimal import Decimal

import pytest

from idlestop.cost import PriceQuote
from idlestop.reporting import build_report
from idlestop.storage import Storage


def seed_history(home, version):
    with sqlite3.connect(home / "idlestop.db") as connection:
        connection.execute("INSERT INTO samples VALUES(120,1,0,0,256,0,'IDLE',3)")
        connection.execute("INSERT INTO gpu_sample_minutes VALUES(120,'GPU-old',0,0,0,256,1,3)")
        connection.execute(
            "INSERT INTO idle_periods(id,start,end,duration,outcome) "
            "VALUES(7,100,1900,1800,'dry-run')"
        )
        connection.execute("INSERT INTO daemon_status VALUES(1,?)", (json.dumps({"ts": 1900}),))
        connection.execute("UPDATE control_state SET pause_until=7300 WHERE id=1")
        connection.execute("INSERT INTO control_requests VALUES(8,100,'cancel',0,NULL)")
        connection.execute(
            "INSERT INTO events VALUES(9,100,?,0)",
            (json.dumps({"ts": 100, "reason": "historical event"}),),
        )
        if version >= 2:
            connection.execute(
                "UPDATE idle_periods SET price_per_hour='2',price_metadata=?,observed_until=1900",
                (PriceQuote(Decimal(2), "none", "synthetic historical rate").to_json(),),
            )
            connection.execute(
                "INSERT INTO notification_attempts"
                "(id,idle_period_id,channel,attempted_at,status,detail) "
                "VALUES(10,7,'ntfy',100,'sent','synthetic')"
            )
            key = "ntfy" if version == 2 else "ntfy:dry_run"
            connection.execute("INSERT INTO notification_limits VALUES(?,100)", (key,))
        if version >= 3:
            connection.execute(
                "INSERT INTO stop_actions(id,idle_period_id,provider,target,mode,requested_at,"
                "accepted_at,status,price_per_hour,savings_cap_hours) "
                "VALUES(11,7,'runpod','synthetic-pod','stop',1950,2000,'accepted','2',12)"
            )
        if version >= 5:
            connection.execute(
                "UPDATE metric_counters SET epoch=100,idle_seconds='1800',"
                "priced_waste_dollars='1',stops=2 WHERE id=1"
            )


@pytest.mark.parametrize("version", range(1, 7))
def test_upgrade_retains_history_controls_prices_and_counter_epoch(legacy_database, version):
    home = legacy_database(version)
    seed_history(home, version)
    db = Storage(home)
    assert db.connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == 6
    assert db.connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert db.connection.execute("SELECT sample_count FROM samples").fetchone()[0] == 3
    assert db.connection.execute("SELECT uuid FROM gpu_sample_minutes").fetchone()[0] == "GPU-old"
    period = db.connection.execute("SELECT * FROM idle_periods").fetchone()
    assert period["start"] == 100 and period["end"] == 1900 and period["duration"] == 1800
    assert period["price_per_hour"] == ("2" if version >= 2 else None)
    assert period["observed_until"] == 1900
    assert db.connection.execute("SELECT pause_until FROM control_state").fetchone()[0] == 7300
    assert db.connection.execute("SELECT acknowledged FROM control_requests").fetchone()[0] is None
    assert db.connection.execute("SELECT mirrored FROM events").fetchone()[0] == 0
    for table in ("diagnosis_windows", "attribution_minutes"):
        assert db.connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0] == 0
    totals = db.metric_totals()
    assert totals["epoch"] == (100 if version >= 5 else None)
    assert totals["idle_seconds"] == ("1800" if version >= 5 else "0")
    assert totals["stops"] == (2 if version >= 5 else 0)
    if version >= 2:
        attempt = db.connection.execute("SELECT * FROM notification_attempts").fetchone()
        assert attempt["id"] == 10 and attempt["kind"] == "dry_run" and attempt["status"] == "sent"
        assert (
            db.connection.execute("SELECT channel FROM notification_limits").fetchone()[0]
            == "ntfy:dry_run"
        )
    report = build_report(db, "all", 3000)
    assert report["idle_seconds"] == 1800
    assert report["estimated_waste_dollars"] == ("1.00" if version >= 2 else None)
    assert report["estimated_saved_dollars"] == ("24.00" if version >= 3 else "0.00")
    db.close()
    # Reopening never replays migrations or doubles persistent counters.
    again = Storage(home)
    assert again.metric_totals() == totals
    again.close()


@pytest.mark.parametrize("version", range(0, 6))
def test_migration_error_rolls_back_all_partial_ddl_and_can_be_retried(
    legacy_database, version, monkeypatch
):
    home = legacy_database(version)
    with sqlite3.connect(home / "idlestop.db") as connection:
        before = list(connection.iterdump())
    original = sqlite3.connect
    marker = f"INSERT INTO schema_version VALUES ({version + 1})"

    class Interrupted(sqlite3.Connection):
        def execute(self, sql, parameters=()):
            cursor = super().execute(sql, parameters)
            if sql == marker:
                raise sqlite3.OperationalError("synthetic migration interruption")
            return cursor

    with monkeypatch.context() as patch:
        patch.setattr(sqlite3, "connect", lambda *a, **kw: original(*a, **kw, factory=Interrupted))
        with pytest.raises(sqlite3.OperationalError, match="synthetic"):
            Storage(home)
    with sqlite3.connect(home / "idlestop.db") as connection:
        assert list(connection.iterdump()) == before
        assert connection.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    db = Storage(home)
    assert db.connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == 6
    db.close()


def test_future_schema_rejection_keeps_existing_rows_and_schema_unchanged(legacy_database):
    home = legacy_database(6)
    seed_history(home, 6)
    with sqlite3.connect(home / "idlestop.db") as connection:
        connection.execute("INSERT INTO schema_version VALUES(999)")
        connection.commit()
        before = list(connection.iterdump())
    with pytest.raises(ValueError, match="newer"):
        Storage(home)
    with sqlite3.connect(home / "idlestop.db") as connection:
        assert list(connection.iterdump()) == before
