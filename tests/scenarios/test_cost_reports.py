"""Exact report totals through the real daemon, fake clock, and SQLite path."""

import math

import pytest

from idlestop.clock import FakeClock
from idlestop.config import Config
from idlestop.cost import amount, usd
from idlestop.daemon import Daemon
from idlestop.gpu.mock import load_scenario
from idlestop.reporting import build_report
from idlestop.storage import Storage


@pytest.mark.parametrize(
    "name,seconds,wasted,potential",
    [
        ("active_training", 0, "0.00", "0.00"),
        ("training_then_forgotten", 27000, "15.00", "14.67"),
        ("epoch_gaps", 0, "0.00", "0.00"),
        ("model_download", 0, "0.00", "0.00"),
        ("forgotten_jupyter", 14990, "8.33", "7.99"),
        ("spiky_dataloader_bound", 0, "0.00", "0.00"),
        ("boot_grace", 0, "0.00", "0.00"),
        ("multi_gpu_partial", 0, "0.00", "0.00"),
        ("multi_gpu_staggered", 0, "0.00", "0.00"),
        ("allowlisted_process", 0, "0.00", "0.00"),
        ("paused", 8990, "4.99", "4.66"),
    ],
)
def test_all_scenarios_have_exact_report_totals(tmp_path, name, seconds, wasted, potential):
    definition = load_scenario(name)
    clock = FakeClock(1_700_000_000)
    config = Config.model_validate(
        {
            "provider": "none",
            "price_per_hour": 2,
            "detection": {"keepalive_processes": definition.keepalive_processes},
        }
    )
    if definition.events:
        database = Storage(tmp_path)
        for event in definition.events:
            assert event.at == 0
            database.request(event.command, clock.time(), event.duration)
        database.close()
    daemon = Daemon(tmp_path, config, clock, mock=name)
    daemon.run(
        max_samples=math.ceil(definition.duration / config.detection.sample_interval),
        use_signals=False,
    )
    database = Storage(tmp_path)
    report = build_report(database, "all", clock.time())
    assert report["idle_seconds"] == seconds
    assert report["estimated_waste_dollars"] == wasted
    assert report["estimated_would_have_saved_dollars"] == potential
    assert report["estimated_saved_dollars"] == "0.00"
    totals = database.metric_totals()
    assert amount(totals["idle_seconds"]) == seconds
    assert usd(amount(totals["priced_waste_dollars"])) == wasted
    assert amount(totals["unpriced_idle_seconds"]) == 0 and totals["stops"] == 0
    expected_findings = {
        "forgotten_jupyter": {"memory_holding"},
        "spiky_dataloader_bound": {"data_loading"},
        "multi_gpu_partial": {"partial_gpu"},
        "multi_gpu_staggered": {"partial_gpu"},
    }
    assert {f["kind"] for f in report["findings"]} == expected_findings.get(name, set())
    if name == "multi_gpu_partial":
        gpu = database.connection.execute(
            "SELECT MIN(idle_fraction) FROM gpu_sample_minutes WHERE gpu_index=1"
        ).fetchone()[0]
        assert gpu == 1  # kept for later partial-GPU diagnosis; not machine waste
        assert report["findings"][0]["estimated_allocated_idle_dollars"] == "5.92"
    database.close()
