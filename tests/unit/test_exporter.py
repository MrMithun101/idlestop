import pytest

from idlestop.exporter import SnapshotUnavailable, _label, read_snapshot, render_metrics
from idlestop.storage import Storage


def status(**changes):
    return {
        "ts": 100,
        "monitor_running": True,
        "known": True,
        "sample_interval": 10,
        "state": "IDLE",
        "gpus": [{"uuid": "GPU-0", "util_gpu": 3}],
        "provider_description": "PRIVATE_SECRET",
        **changes,
    }


def counters(**changes):
    return {
        "epoch": 50,
        "idle_seconds": "100",
        "priced_waste_dollars": "0.125",
        "unpriced_idle_seconds": "0",
        "stops": 2,
        **changes,
    }


def samples(text):
    return dict(
        line.rsplit(" ", 1) for line in text.splitlines() if line and not line.startswith("#")
    )


def test_stable_metric_names_types_units_labels_and_no_private_fields():
    text = render_metrics(status(), counters(), 110)
    result = samples(text)
    assert result['idlestop_gpu_utilization{gpu="GPU-0"}'] == "3"
    assert result['idlestop_machine_state{state="IDLE"}'] == "1"
    assert result['idlestop_machine_state{state="UNKNOWN"}'] == "0"
    assert result["idlestop_idle_seconds_total"] == "100"
    assert result["idlestop_estimated_waste_dollars_total"] == "0.125"
    assert result["idlestop_stops_total"] == "2"
    assert "# TYPE idlestop_stops_total counter\n" in text
    assert "# TYPE idlestop_gpu_utilization gauge\n" in text
    assert text.endswith("\n") and "PRIVATE" not in text and "uid" not in text


@pytest.mark.parametrize(
    "change,now",
    [
        ({"known": False}, 110),
        ({}, 161),
        ({"monitor_running": False}, 110),
        ({}, 99),
        ({"state": "UNSUPPORTED"}, 110),
        ({"gpus": []}, 110),
    ],
)
def test_unknown_stale_stopped_or_future_never_invent_zero_load(change, now):
    result = samples(render_metrics(status(**change), counters(), now))
    assert not any(k.startswith("idlestop_gpu_utilization{") for k in result)
    assert result['idlestop_machine_state{state="UNKNOWN"}'] == "1"
    assert result["idlestop_telemetry_known"] == "0"
    assert result["idlestop_idle_seconds_total"] == "100"


def test_unpriced_time_omits_full_cost_but_retains_priced_subtotal():
    result = samples(render_metrics(status(), counters(unpriced_idle_seconds="5"), 110))
    assert "idlestop_estimated_waste_dollars_total" not in result
    assert result["idlestop_priced_waste_dollars_total"] == "0.125"
    assert result["idlestop_unpriced_idle_seconds_total"] == "5"


@pytest.mark.parametrize(
    "bad",
    [
        {"epoch": None},
        {"stops": -1},
        {"stops": "1.2"},
        {"idle_seconds": "nan"},
        {"priced_waste_dollars": "1e1000"},
        {"unpriced_idle_seconds": "101"},
    ],
)
def test_invalid_counter_snapshots_fail_categorically(bad):
    with pytest.raises(SnapshotUnavailable, match="invalid_snapshot"):
        render_metrics(status(), counters(**bad), 110)


def test_label_escaping_and_explicit_staleness():
    assert _label('a\\b\n"c') == 'a\\\\b\\n\\"c'
    assert (
        samples(render_metrics(status(), counters(), 161, stale_after=90))[
            "idlestop_snapshot_fresh"
        ]
        == "1"
    )
    with pytest.raises(SnapshotUnavailable):
        render_metrics(status(), counters(), 110, stale_after=0)


def test_read_only_snapshot_never_creates_or_migrates_home(tmp_path):
    missing = tmp_path / "missing"
    with pytest.raises(SnapshotUnavailable):
        read_snapshot(missing)
    assert not missing.exists()
    db = Storage(tmp_path)
    with pytest.raises(SnapshotUnavailable):
        read_snapshot(tmp_path)
    db.advance_idle(50, 0, True, 10)
    db.write_status(status())
    before = db.connection.total_changes
    actual_status, actual_counters = read_snapshot(tmp_path)
    assert actual_status == status() and actual_counters["epoch"] == 50
    assert db.connection.total_changes == before
    db.connection.execute("DELETE FROM schema_version")
    db.connection.execute("INSERT INTO schema_version VALUES(4)")
    db.connection.commit()
    with pytest.raises(SnapshotUnavailable, match="schema_not_supported"):
        read_snapshot(tmp_path)
    assert db.connection.execute("SELECT MAX(version) FROM schema_version").fetchone()[0] == 4
    db.close()


def test_corrupt_or_oversized_status_withholds_snapshot(tmp_path):
    db = Storage(tmp_path)
    db.advance_idle(50, 0, True, 10)
    for payload in ("not json", "x" * 65537):
        db.connection.execute("INSERT OR REPLACE INTO daemon_status VALUES(1,?)", (payload,))
        db.connection.commit()
        with pytest.raises(SnapshotUnavailable):
            read_snapshot(tmp_path)
    db.close()
