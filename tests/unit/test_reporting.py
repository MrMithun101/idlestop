import json
import sqlite3
import time
from datetime import datetime, timezone
from decimal import Decimal

import pytest

from idlestop.cost import PriceQuote
from idlestop.policy import Transition
from idlestop.reporting import build_report, report_window
from idlestop.storage import SCHEMA, Storage


def event(ts, before, after):
    return Transition(ts, before, after, "test observation", 30, 0, 0)


def period(db, start, end, rate="2", cancel=600):
    quote = PriceQuote(None if rate is None else Decimal(rate), "runpod", "synthetic fixture")
    db.record_transition(event(start, "ACTIVE", "IDLE"), quote, cancel_window=cancel)
    db.record_transition(event(end, "IDLE", "ACTIVE"))


def test_exact_cost_and_cancel_window_with_historical_snapshot(tmp_path):
    db = Storage(tmp_path)
    period(db, 100, 7300, "1.89")
    report = build_report(db, "all", now=10_000)
    assert report["idle_seconds"] == 7200
    assert report["estimated_waste_dollars"] == "3.78"
    assert report["would_have_saved_seconds"] == 6600
    assert report["estimated_would_have_saved_dollars"] == "3.47"
    assert report["estimated_saved_dollars"] == "0.00"
    assert not report["is_what_if"]
    assert db.connection.execute("SELECT price_per_hour FROM idle_periods").fetchone()[0] == "1.89"
    changed = build_report(db, "all", now=10_000, price_override=4)
    assert changed["estimated_waste_dollars"] == "8.00" and changed["is_what_if"]
    assert changed["biggest_idle_periods"][0]["historical_price_quote"]["hourly_usd"] == "1.89"
    assert build_report(db, "all", now=10_000)["estimated_waste_dollars"] == "3.78"
    db.close()


def test_unpriced_history_is_not_a_zero_dollar_total(tmp_path):
    db = Storage(tmp_path)
    period(db, 100, 3700, "2")
    period(db, 4000, 7600, None)
    report = build_report(db, "all", now=8000)
    assert report["estimated_waste_dollars"] is None
    assert report["estimated_would_have_saved_dollars"] is None
    assert report["priced_waste_subtotal_dollars"] == "2.00"
    assert report["unpriced_idle_seconds"] == 3600
    assert build_report(db, "all", now=8000, price_override=0)["estimated_waste_dollars"] == "0.00"
    assert json.loads(json.dumps(report))["estimated"] is True
    db.close()


def test_round_total_after_aggregation(tmp_path):
    db = Storage(tmp_path)
    period(db, 100, 1900, "0.01")
    period(db, 2000, 3800, "0.01")
    assert build_report(db, "all", now=4000)["estimated_waste_dollars"] == "0.01"
    db.close()


def test_report_clips_period_at_window_boundary(tmp_path):
    db = Storage(tmp_path)
    now = 1_700_000_000
    since = now - 168 * 3600
    period(db, since - 3600, since + 3600)
    result = build_report(db, "week", now)
    assert result["idle_seconds"] == 3600
    assert result["estimated_waste_dollars"] == "2.00"
    assert result["estimated_would_have_saved_dollars"] == "2.00"
    assert result["biggest_idle_periods"][0]["start"] == since
    db.close()


def test_stale_open_period_uses_last_observation_and_not_current_time(tmp_path):
    db = Storage(tmp_path)
    db.advance_idle(100, 0, True, 10)
    db.record_transition(event(100, "ACTIVE", "IDLE"), PriceQuote(Decimal("3.6"), "none", "config"))
    db.advance_idle(110, 10, True, 10)
    assert build_report(db, "all", now=10000)["idle_seconds"] == 10
    db.close()  # simulate a process exit without calling finish_idle
    db = Storage(tmp_path)
    db.finish_idle(10000)
    assert build_report(db, "all", now=10000)["estimated_waste_dollars"] == "0.01"
    db.close()


def test_unknown_gap_and_clock_jump_do_not_extend_period(tmp_path):
    for known, wall, mono in [(False, 120, 20), (True, 1000, 900), (True, 1000, 20)]:
        directory = tmp_path / f"{known}-{wall}-{mono}"
        db = Storage(directory)
        db.advance_idle(100, 0, True, 10)
        db.record_transition(event(100, "ACTIVE", "IDLE"))
        db.advance_idle(110, 10, True, 10)
        db.advance_idle(wall, mono, known, 10)
        checkpoint = db.observed_idle_until()
        assert checkpoint == 110
        db.record_transition(event(wall, "IDLE", "ACTIVE"), end_at=checkpoint)
        assert build_report(db, "all", now=2000)["idle_seconds"] == 10
        db.close()


def test_v1_migration_does_not_invent_prices_or_crash_downtime(tmp_path):
    with sqlite3.connect(tmp_path / "idlestop.db") as connection:
        connection.executescript(
            "CREATE TABLE schema_version(version INTEGER PRIMARY KEY);" + SCHEMA
        )
        connection.execute("INSERT INTO schema_version VALUES (1)")
        connection.execute(
            "INSERT INTO idle_periods(start,end,duration,outcome) VALUES(100,200,100,'dry-run')"
        )
        connection.execute("INSERT INTO idle_periods(start,outcome) VALUES(300,'dry-run')")
        connection.execute("INSERT INTO daemon_status VALUES(1,?)", (json.dumps({"ts": 350}),))
    db = Storage(tmp_path)
    db.finish_idle(10000)
    report = build_report(db, "all", now=10000)
    assert report["idle_seconds"] == 150
    assert report["estimated_waste_dollars"] is None
    assert build_report(db, "all", now=10000, price_override=6)["estimated_waste_dollars"] == "0.25"
    assert db.connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == 6
    db.close()


def test_empty_report_and_invalid_time():
    assert build_report(None, "all", now=100)["estimated_waste_dollars"] == "0.00"
    with pytest.raises(ValueError):
        report_window("today", float("nan"))


@pytest.mark.parametrize(
    "at,midnight",
    [
        (
            datetime(2026, 3, 8, 12, tzinfo=timezone.utc),
            datetime(2026, 3, 8, 5, tzinfo=timezone.utc),
        ),
        (
            datetime(2026, 11, 1, 12, tzinfo=timezone.utc),
            datetime(2026, 11, 1, 4, tzinfo=timezone.utc),
        ),
    ],
)
def test_today_midnight_handles_daylight_saving_change(monkeypatch, at, midnight):
    try:
        with monkeypatch.context() as environment:
            environment.setenv("TZ", "EST5EDT,M3.2.0,M11.1.0")
            time.tzset()
            assert report_window("today", at.timestamp())[0] == midnight.timestamp()
            assert report_window("week", at.timestamp())[0] == at.timestamp() - 168 * 3600
    finally:
        time.tzset()


def test_notification_attempts_persist_once_per_period_and_cooldown(tmp_path):
    db = Storage(tmp_path)
    db.record_transition(event(100, "ACTIVE", "IDLE"))
    period_id = db.current_idle()["id"]
    attempt = db.claim_notification(period_id, "ntfy", 100, 1000)
    assert attempt is not None
    db.finish_notification(attempt, False, "timeout")
    assert db.claim_notification(period_id, "ntfy", 1200, 1000) is None
    db.record_transition(event(200, "IDLE", "ACTIVE"))
    db.record_transition(event(300, "ACTIVE", "IDLE"))
    next_period = db.current_idle()["id"]
    assert db.claim_notification(next_period, "ntfy", 300, 1000) is None
    db.close()
    db = Storage(tmp_path)
    second = db.claim_notification(next_period, "ntfy", 1100, 1000)
    assert second is not None
    db.finish_notification(second, True, "accepted")
    assert db.claim_notification(next_period, "slack", 1100, 1000) is not None
    db.interrupt_notifications()
    statuses = [
        r[0] for r in db.connection.execute("SELECT status FROM notification_attempts ORDER BY id")
    ]
    assert statuses == ["failed", "sent", "interrupted"]
    with pytest.raises(ValueError):
        db.claim_notification(next_period, "unknown", 1100, 1000)
    db.close()
