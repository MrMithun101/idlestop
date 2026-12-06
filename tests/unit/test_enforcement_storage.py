import sqlite3
from decimal import Decimal

from idlestop.cost import PriceQuote
from idlestop.policy import Transition
from idlestop.reporting import build_report, report_window
from idlestop.storage import SCHEMA, SCHEMA_2, Storage


def warning(db, rate="2", start=100):
    db.record_transition(
        Transition(start, "ACTIVE", "WARNING", "synthetic", 30, 0, 0),
        PriceQuote(None if rate is None else Decimal(rate), "runpod", "synthetic"),
    )
    return db.current_idle()["id"]


def test_schema2_migration_preserves_attempts_and_cooldowns(tmp_path):
    with sqlite3.connect(tmp_path / "idlestop.db") as connection:
        connection.executescript(
            "CREATE TABLE schema_version(version INTEGER PRIMARY KEY);" + SCHEMA + SCHEMA_2
        )
        connection.execute("INSERT INTO schema_version VALUES (2)")
        connection.execute("INSERT INTO idle_periods(id,start,outcome) VALUES(1,100,'dry-run')")
        connection.execute(
            "INSERT INTO notification_attempts VALUES(1,1,'ntfy',100,'sent','accepted')"
        )
        connection.execute("INSERT INTO notification_limits VALUES('ntfy',100)")
    db = Storage(tmp_path)
    assert db.claim_notification(1, "ntfy", 2000, 100) is None
    assert db.claim_notification(1, "ntfy", 101, 100, "warning") is not None
    assert db.claim_notification(1, "ntfy", 102, 100, "cancelled") is not None
    db.record_transition(Transition(200, "IDLE", "ACTIVE", "cancelled", 0, 0, 0))
    assert db.claim_notification(1, "ntfy", 202, 100, "error") is not None
    assert db.connection.execute(
        "SELECT kind,status FROM notification_attempts WHERE id=1"
    ).fetchone()[:] == ("dry_run", "sent")
    db.close()


def test_stop_request_forecast_then_restart_uses_historical_rate(tmp_path):
    db = Storage(tmp_path)
    period = warning(db)
    db.record_transition(Transition(700, "WARNING", "PRE_STOP_HOOK", "hook", 40, 0, 0))
    action = db.begin_stop_action(period, "runpod", "synthetic-pod", "stop", 710)
    db.finish_stop_action(action, 720, True, "accepted")
    report = build_report(db, "all", 1000)
    assert report["estimated_waste_dollars"] == "0.33"
    assert report["estimated_would_have_saved_dollars"] == "0.00"
    assert report["estimated_saved_dollars"] == "24.00"
    assert report["stop_estimates"][0]["shutdown_confirmed"] is False
    db.recover_stop_actions(4320, "runpod", "other-pod")
    assert build_report(db, "all", 5000)["estimated_saved_dollars"] == "24.00"
    db.recover_stop_actions(4320, "runpod", "synthetic-pod")
    assert build_report(db, "all", 5000)["estimated_saved_dollars"] == "2.00"
    assert build_report(db, "all", 5000, 3)["estimated_saved_dollars"] == "3.00"
    estimate = build_report(db, "all", 5000, 3)["stop_estimates"][0]
    assert estimate["price_per_hour"] == "3"
    assert estimate["historical_price_quote"]["hourly_usd"] == "2"
    assert db.connection.execute("SELECT price_per_hour FROM stop_actions").fetchone()[0] == "2"
    db.close()


def test_failed_and_abandoned_requests_never_invent_savings(tmp_path):
    db = Storage(tmp_path)
    period = warning(db)
    action = db.begin_stop_action(period, "generic", "synthetic", "stop", 200)
    db.recover_stop_actions(400, "generic", "synthetic")
    assert (
        db.connection.execute("SELECT status FROM stop_actions").fetchone()[0] == "delivery_unknown"
    )
    assert build_report(db, "all", 500)["estimated_saved_dollars"] == "0.00"
    db.finish_stop_action(action, 500, False, "timeout")
    assert not db.stop_estimates(0, 600)
    db.close()


def test_unknown_savings_rate_and_acceptance_date_attribution(tmp_path):
    db = Storage(tmp_path)
    now = 1_800_000_000
    midnight, _ = report_window("today", now)
    period = warning(db, rate=None, start=midnight - 100)
    action = db.begin_stop_action(period, "runpod", "synthetic", "stop", midnight - 50)
    db.finish_stop_action(action, midnight - 40, True, "accepted")
    assert build_report(db, "today", now)["estimated_saved_dollars"] == "0.00"
    report = build_report(db, "all", now)
    assert report["estimated_saved_dollars"] is None
    assert report["unpriced_saved_seconds"] == 43200
    assert build_report(db, "all", now, 2)["estimated_saved_dollars"] == "24.00"
    db.close()
