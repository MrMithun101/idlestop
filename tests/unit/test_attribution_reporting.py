import sqlite3

from typer.testing import CliRunner

from idlestop.attribution import AttributionMinute, UserShare, summarize_attribution
from idlestop.cli import app
from idlestop.reporting import build_report
from idlestop.storage import SCHEMA, SCHEMA_2, SCHEMA_3, SCHEMA_4, SCHEMA_5, Storage


def record(start=0, uid=1000, scope="host_effective_uid"):
    return AttributionMinute(
        start=start,
        end=start + 60,
        gpu_uuid="GPU-0",
        gpu_index=0,
        scope=scope,
        threshold_mb=256,
        shares=[
            UserShare(
                uid=uid, gpu_seconds=60, known_memory_mib_seconds=30720, max_process_memory_mb=512
            )
        ],
    )


def test_report_groups_uids_preserves_unknowns_and_prorates_minutes(tmp_path):
    db = Storage(tmp_path)
    db.record_attribution(
        "session", [record(), record(60), record(120, None), record(180, 1000, "synthetic")]
    )
    db.record_attribution("session", [record()])  # Idempotent publication.
    payload = summarize_attribution(db.attributions(30, 240), 30, 240)
    assert payload["attribution_record_count"] == 4 and payload["attribution_gpu_seconds"] == 210
    user = next(
        r
        for r in payload["user_attribution"]
        if r["uid"] == 1000 and r["scope"] == "host_effective_uid"
    )
    assert user["gpu_seconds"] == 90 and user["range_clipping_approximate"]
    assert user["memory_mib_seconds"] == 46080 and user["max_reported_process_memory_mb"] == 512
    assert len(payload["user_attribution"]) == 3  # Synthetic identities never merge with host UIDs.
    report = build_report(db, "all", now=240, price_override=999)
    assert report["estimated_waste_dollars"] == "0.00"
    assert report["attribution_gpu_seconds"] == 240 and "estimated_dollars" not in str(payload)
    db.cleanup(121)
    assert len(list(db.attributions(0, 1000))) == 2
    db.close()


def test_unmeasured_memory_is_not_zero_and_text_uses_uid_only(tmp_path):
    row = record(uid=None)
    row.shares = [
        UserShare(gpu_seconds=60, unknown_memory_gpu_seconds=60, reasons=["owners_incomplete"])
    ]
    db = Storage(tmp_path)
    db.record_attribution("s", [row, record(60)])
    db.close()
    db = Storage(tmp_path)
    payload = build_report(db, "all", now=120)
    db.close()
    unknown = next(r for r in payload["user_attribution"] if r["uid"] is None)
    assert unknown["memory_mib_seconds"] is None and unknown["known_memory_mib_seconds"] == 0
    result = CliRunner().invoke(app, ["report", "--all", "--home", str(tmp_path)])
    assert (
        result.exit_code == 0 and "UID 1000" in result.output and "Unknown owner" in result.output
    )
    assert "per-user dollar charges" in " ".join(result.output.split())
    assert "Memory evidence incomplete" in result.output
    assert "512 MiB" in result.output and "MiB-hours" in result.output
    assert "Unknown owner (host UID scope)" in " ".join(result.output.split())


def test_schema_5_upgrade_preserves_counter_epoch_without_inventing_attribution(tmp_path):
    connection = sqlite3.connect(tmp_path / "idlestop.db")
    connection.executescript(SCHEMA + SCHEMA_2 + SCHEMA_3 + SCHEMA_4 + SCHEMA_5)
    connection.execute("CREATE TABLE schema_version(version INTEGER PRIMARY KEY)")
    connection.execute("INSERT INTO schema_version VALUES(5)")
    connection.execute("UPDATE metric_counters SET epoch=100,idle_seconds='60' WHERE id=1")
    connection.commit()
    connection.close()
    db = Storage(tmp_path)
    assert db.metric_totals()["epoch"] == 100 and db.metric_totals()["idle_seconds"] == "60"
    assert list(db.attributions(0, 1000)) == []
    assert db.connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == 6
    db.close()


def test_routine_daemon_cost_query_skips_both_history_sections(tmp_path, monkeypatch):
    db = Storage(tmp_path)

    def forbidden(*args):
        raise AssertionError("historical attribution queried")

    monkeypatch.setattr(db, "attributions", forbidden)
    payload = build_report(db, "all", now=100, include_findings=False, include_attribution=False)
    assert "user_attribution" not in payload and "findings" not in payload
    db.close()
