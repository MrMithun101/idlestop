import sqlite3

from idlestop.cost import PriceQuote, amount
from idlestop.policy import Transition
from idlestop.storage import SCHEMA, SCHEMA_2, SCHEMA_3, SCHEMA_4, Storage


def enter(db, ts, rate=2):
    db.record_transition(
        Transition(ts, "ACTIVE", "IDLE", "synthetic", 30, 0, 0),
        PriceQuote(None if rate is None else amount(rate), "none", "synthetic"),
    )


def test_counter_epoch_observed_costs_retention_and_restart(tmp_path):
    db = Storage(tmp_path)
    assert db.metric_totals()["epoch"] is None
    db.advance_idle(100, 0, True, 10)
    enter(db, 100, 2)
    db.advance_idle(110, 10, True, 10)
    db.advance_idle(120, 20, True, 10)
    totals = db.metric_totals()
    assert totals["epoch"] == 100 and amount(totals["idle_seconds"]) == 20
    assert amount(totals["priced_waste_dollars"]) == amount(20) * 2 / 3600
    assert amount(totals["unpriced_idle_seconds"]) == 0
    db.finish_idle(10000)
    db.cleanup(10001)
    assert not db.periods(0, 20000) and db.metric_totals() == totals
    db.close()
    db = Storage(tmp_path)
    assert db.metric_totals() == totals
    db.advance_idle(20000, 0, True, 10)  # Restart gap is not observed history.
    enter(db, 20000, 3)
    db.advance_idle(20010, 10, True, 10)
    assert amount(db.metric_totals()["idle_seconds"]) == 30
    assert (
        amount(db.metric_totals()["priced_waste_dollars"])
        == amount(20) * 2 / 3600 + amount(10) * 3 / 3600
    )
    db.close()


def test_unknown_telemetry_gaps_and_counter_watermark(tmp_path):
    db = Storage(tmp_path)
    db.advance_idle(100, 0, True, 10)
    enter(db, 100, None)
    db.advance_idle(110, 10, True, 10)
    db.advance_idle(120, 20, False, 10)
    db.advance_idle(130, 30, True, 10)
    db.advance_idle(140, 40, True, 10)
    db.advance_idle(1000, 100, True, 10)
    totals = db.metric_totals()
    assert amount(totals["idle_seconds"]) == amount(totals["unpriced_idle_seconds"]) == 20
    assert amount(totals["priced_waste_dollars"]) == 0
    db.close()


def test_tolerated_backward_wall_time_never_double_counts(tmp_path):
    db = Storage(tmp_path)
    db.advance_idle(100, 0, True, 10)
    enter(db, 100, 0)
    for wall, tick in [(110, 10), (109, 11), (110, 12), (111, 13)]:
        db.advance_idle(wall, tick, True, 10)
    assert amount(db.metric_totals()["idle_seconds"]) == 11
    assert amount(db.metric_totals()["priced_waste_dollars"]) == 0
    db.close()


def test_accepted_requests_count_once_failed_and_unknown_are_not_stops(tmp_path):
    db = Storage(tmp_path)
    enter(db, 100)
    pid = db.current_idle()["id"]
    failed = db.begin_stop_action(pid, "runpod", "synthetic", "stop", 110)
    db.finish_stop_action(failed, 120, False, "unknown")
    assert db.metric_totals()["stops"] == 0
    action = db.begin_stop_action(pid, "runpod", "synthetic", "stop", 130)
    db.finish_stop_action(action, 140, True, "accepted")
    db.finish_stop_action(action, 141, True, "duplicate")
    assert db.metric_totals()["stops"] == 1 and db.metric_totals()["epoch"] == 140
    db.finish_idle(150)
    db.cleanup(999999)
    assert db.metric_totals()["stops"] == 1
    db.close()


def test_upgrade_does_not_backfill_retained_or_deleted_history(tmp_path):
    conn = sqlite3.connect(tmp_path / "idlestop.db")
    conn.executescript(SCHEMA + SCHEMA_2 + SCHEMA_3 + SCHEMA_4)
    conn.execute("CREATE TABLE schema_version(version INTEGER PRIMARY KEY)")
    conn.execute("INSERT INTO schema_version VALUES(4)")
    conn.execute(
        "INSERT INTO idle_periods(start,end,outcome,price_per_hour) VALUES(0,100,'dry-run','2')"
    )
    conn.commit()
    conn.close()
    db = Storage(tmp_path)
    assert amount(db.metric_totals()["idle_seconds"]) == 0 and db.metric_totals()["epoch"] is None
    db.advance_idle(1000, 0, True, 10)
    assert db.metric_totals()["epoch"] == 1000
    db.close()
